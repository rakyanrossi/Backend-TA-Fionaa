# TA Fionna — Backend FastAPI menggunakan Random Forest ASLI Colab

**Model tidak dilatih ulang.** `random_forest_fionna.joblib`, `konfigurasi_model.json`, dan `historis_penjualan.csv` adalah hasil ekspor Colab Cell #224 sebagaimana file ZIP yang dikirim.

## Data 2026 yang dipakai

- File sumber: `Data Penjualan Unit 3 Bulan Terakhir Jan - Mar 26.xlsx` → sheet `Data Ori`.
- Historis model hanya mencakup **kode D540**. Di Excel 2026, `Cabang=A` memiliki `Filling Number` berawalan **D540**, total **250 transaksi**: Januari **100**, Februari **90**, Maret **60**.
- Cabang `B/D542` sebanyak 66 dan `C/D543` sebanyak 94, **dikecualikan** dari prediksi D540. Jika semua cabang digabung akan ada 410 transaksi, tetapi ini *bukan* cakupan yang sama dengan training model.
- Tipe `NEW AYLA` dinormalisasi ke `AYLA`, `NEW ROCKY` ke `ROCKY`, sesuai notebook.
- Sembilan tipe kendaraan diwakili dalam CSV bulanan (nilai 0 untuk tipe tanpa transaksi dalam bulan yang tercatat). Ini **tidak** berarti bulan yang belum dilaporkan dianggap nol.
- Status Januari, Februari, dan Maret 2026 **provisional**: file mencakup sampai akhir setiap bulan, tetapi kelengkapan laporan/closing harus dikonfirmasi oleh pemilik data.

## Instalasi

1. Siapkan Python **3.11 atau 3.12** dan virtual environment baru.
2. Masuk ke folder ini:
   ```bash
   python -m venv .venv
   # Windows PowerShell
   .venv\Scripts\Activate.ps1
   # macOS/Linux
   # source .venv/bin/activate
   pip install -r requirements.txt
   python -c "import sklearn; print(sklearn.__version__)"
   ```
   Pastikan versi tercetak **1.6.1** karena model disimpan dalam scikit-learn 1.6.1. Model `.joblib` dari versi sklearn lain bisa gagal di-load atau menghasilkan perilaku tidak kompatibel.
3. Jalankan server: `uvicorn main:app --reload --port 8000`
4. Buka `http://localhost:8000/docs` untuk menguji API lewat Swagger UI.

## Endpoint

| Endpoint | Keterangan |
|---|---|
| `/health` | Status dan pemeriksaan versi dependency/model, checksum berkas |
| `/api/metadata` | Tipe mobil, 13 fitur, batas training, status data |
| `/api/actuals` | Aktual D540 Januari–Maret 2026 dan status bulan |
| `/api/prices` | Median harga Total A/R per tipe dari cabang D540 2026 |
| `/api/predict?period=2026-04` | Forecast April 2026; default **tidak** memakai bulan provisional sebagai lag |
| `/api/predict?period=2026-04&use_provisional=true` | Simulasi forecast menggunakan actual Jan–Mar 2026 sebagai lag; hasil masih provisional |
| `/api/predict?period=2026-04&tipe=TERIOS&use_provisional=true` | Forecast satu tipe mobil |
| `/api/dashboard?period=2026-04` | KPI, tipe, tren aktual, status/revenue untuk frontend |
| `/api/evaluasi-awal-2026` | Evaluasi tambahan 2026, rekursif dari Des 2025 |
| `/api/evaluasi-awal-2026?use_provisional=true` | Evaluasi *rolling one-step* dengan aktual sebelumnya |
| `/api/feature-importance` | Importansi dari model asli yang sudah di-fit |

## Aturan penting sistem

- **Tidak ada proses `fit()` / retraining** di dalam backend. Model dimuat menggunakan `joblib.load`.
- Fitur prediksi dibangun dengan urutan yang sama persis dengan konfigurasi ekspor Colab; `lag_1,2,3,6,12`, rata-rata historis tiga/enam bulan, kalender, dan sin/cos bulan. `sales_change` memang **tidak** digunakan pada Cell #221–#224.
- Untuk prediksi beberapa bulan ke depan, program melakukan *recursive forecasting*. Bila bulan sebelumnya belum dikonfirmasi, prediksi bulan tersebut dipakai sebagai input bagi prediksi bulan berikutnya. Nilai prediksi negatif diklip ke 0 dan dibulatkan per tipe menggunakan `floor(x+0.5)` seperti Cell #224.
- **Aktual bulan target tidak pernah digunakan sebagai fitur** untuk meramalkan bulan itu sendiri. `use_provisional=true` hanya memasukkan aktual pada *bulan-bulan sebelumnya*.
- Setelah staf bisnis memastikan bahwa bulan Januari–Maret **benar-benar ditutup**, edit `data/status_bulan_2026.json` dari `provisional` menjadi `confirmed` (berdasarkan verifikasi, bukan sekadar terdapat tanggal 31). Restart backend. Bulan confirmed akan otomatis dipakai sebagai sumber lag.
- Harga estimasi adalah median nilai kolom `Harga Total A/R` per tipe (cabang D540 pada Jan–Mar 2026). Ini **bukan** regresor Random Forest dan bukan jaminan pendapatan/omzet sebenarnya. Label UI disarankan **"Estimasi Nilai A/R"** sampai makna bisnis kolom disepakati.
- Jika model dipakai Oktober 2026 tanpa aktual April–September, seluruh bulan sesudah Maret akan dihasilkan secara rekursif. **Ketidakpastian meningkat** semakin jauh periode prediksi, walaupun aplikasi bisa menghitungnya.
- Jangan membagikan raw Excel berisi nomor mesin, alamat, atau nama pelanggan ke frontend. Backend ini hanya menggunakan ringkasan agregat.
- Jangan menerima atau memuat berkas `.joblib` dari pengguna yang tidak dipercaya. Format pickle/joblib dapat mengeksekusi kode saat dibuka.

## Penting untuk BAB IV

Hasil evaluasi testing Cell #222 (Sep 2024–Des 2025) tetap menjadi hasil evaluasi utama penelitian. Endpoint `/api/evaluasi-awal-2026` menyediakan pengujian tambahan pada data baru. Jangan mencampurkan MAE dari dua rancangan evaluasi yang berbeda tanpa penjelasan metodologi.

## Batas saat pembuatan paket ini

Lingkungan pembuatan saat ini mempunyai scikit-learn 1.8.0, sedangkan model disimpan dengan 1.6.1. Model asli dapat diperiksa strukturnya, tetapi pengujian akhir di environment versi **1.6.1** belum dilakukan di sini; jalankan `pip install -r requirements.txt` lalu uji `/health`, `/api/predict?period=2026-01` dan cek kesamaan prediksi Januari dengan Colab (83 unit). Tidak perlu ekspor atau training ulang.
