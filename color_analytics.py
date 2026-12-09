import json
from collections import Counter
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query


router = APIRouter()

DATA_FILE = (
    Path(__file__).resolve().parent
    / "data"
    / "analisis_warna.json"
)


@router.get("/api/color-analysis")
def color_analysis(
    tahun: int | None = Query(default=None),
    tipe: str = Query(default="ALL"),
):
    try:
        payload = json.loads(
            DATA_FILE.read_text(encoding="utf-8")
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail=(
                "Data analisis warna belum tersedia. "
                "Jalankan build_color_data.py di backend."
            ),
        )
    except (OSError, json.JSONDecodeError):
        raise HTTPException(
            status_code=503,
            detail="Berkas agregat analisis warna tidak dapat dibaca.",
        )

    if payload.get("schema_version") != 1:
        raise HTTPException(
            status_code=503,
            detail="Versi berkas analisis warna tidak sesuai.",
        )

    rows = payload.get("rows", [])

    available_years = sorted(
        {row["tahun"] for row in rows},
        reverse=True,
    )

    if not available_years:
        raise HTTPException(
            status_code=503,
            detail="Data analisis warna masih kosong.",
        )

    selected_year = (
        available_years[0]
        if tahun is None
        else tahun
    )

    if selected_year not in available_years:
        raise HTTPException(
            status_code=422,
            detail="Tahun tidak tersedia pada data analisis warna.",
        )

    year_rows = [
        row
        for row in rows
        if row["tahun"] == selected_year
    ]

    # None tetap berarti kategori tipe yang tidak tercatat.
    available_types = sorted(
        {row["tipe"] for row in year_rows},
        key=lambda value: (value is None, value or ""),
    )

    # ALL adalah pilihan semua tipe.
    # MISSING adalah pilihan untuk tipe kosong, jika ada.
    if tipe == "ALL":
        selected_rows = year_rows
    else:
        selected_type = None if tipe == "MISSING" else tipe

        if selected_type not in available_types:
            raise HTTPException(
                status_code=422,
                detail="Tipe unit tidak tersedia pada tahun terpilih.",
            )

        selected_rows = [
            row
            for row in year_rows
            if row["tipe"] == selected_type
        ]

    color_counts = Counter()

    for row in selected_rows:
        color_counts[row["warna"]] += row["unit"]

    total_units = sum(color_counts.values())
    missing_color_units = color_counts.get(None, 0)

    ordered_colors = sorted(
        (
            (label, units)
            for label, units in color_counts.items()
            if label is not None
        ),
        key=lambda item: (-item[1], item[0]),
    )

    def item(label, units):
        return {
            "label": label,
            "unit": units,
            "persen": (
                units / total_units * 100
                if total_units
                else 0
            ),
        }

    chart = [
        {
            **item(label, units),
            "kind": "warna",
        }
        for label, units in ordered_colors[:5]
    ]

    other_units = sum(
        units
        for _, units in ordered_colors[5:]
    )

    if other_units:
        chart.append(
            {
                **item("Lainnya", other_units),
                "kind": "lainnya",
            }
        )

    if missing_color_units:
        chart.append(
            {
                **item(
                    "Warna tidak tercatat",
                    missing_color_units,
                ),
                "kind": "kosong",
            }
        )

    details = [
        item(label, units)
        for label, units in ordered_colors
    ]

    if missing_color_units:
        details.append(
            item(
                "Warna tidak tercatat",
                missing_color_units,
            )
        )

    return {
        "scope": "D540 / A",
        "tahun": selected_year,
        "tipe": tipe,
        "tahun_tersedia": available_years,
        "tipe_tersedia": [
            {
                "value": (
                    "MISSING"
                    if unit_type is None
                    else unit_type
                ),
                "label": (
                    "Tipe tidak tercatat"
                    if unit_type is None
                    else unit_type
                ),
            }
            for unit_type in available_types
        ],
        "total_unit": total_units,
        "jumlah_label_warna": len(ordered_colors),
        "unit_tanpa_warna": missing_color_units,
        "keterangan_periode": (
            "Data tersedia Januari–Maret 2026."
            if selected_year == 2026
            else f"Data transaksi tahun {selected_year}."
        ),
        "chart": chart,
        "rincian": details,
    }