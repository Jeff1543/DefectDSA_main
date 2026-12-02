"""
Impor pintar: membaca kolom apa pun yang dibawa pengguna, lalu merapikannya
menjadi data yang siap dihitung.

Yang dikerjakan (semuanya dicatat di daftar `changes` agar pengguna tahu
apa yang diubah sistem):
  1. Angka "kotor" -> angka: "27,5 °C", "65 %", "1.234,5", "Rp 2.000".
  2. Nama kolom dirapikan (spasi ganda / baris baru di dalam sel header).
  3. Nilai kategori yang cuma beda huruf besar/kecil atau spasi digabung
     ("Tinggi", "tinggi ", "TINGGI" -> satu kelompok).
  4. Format PANJANG (kolom Lokasi + kolom Nilai) -> format LEBAR
     (satu kolom per lokasi tubuh).
  5. Tiap kolom dikenali artinya (Suhu, Kelembapan, Ketinggian, Pipi, ...)
     berikut peran yang disarankan, memakai sinonim Indonesia/Inggris.
  6. Kelengkapan: untuk tiap metode (ANOVA...Regresi) dicek apakah data
     sudah cukup, dan bila belum, apa yang harus ditambahkan.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from app.api.core.config import MAX_FACTOR_LEVELS

# ------------------------------------------------------------------
# Kamus kolom (Indonesia + Inggris + singkatan umum)
# ------------------------------------------------------------------

LOCATIONS = {
    "pipi": ("Pipi", r"pipi|cheek|face|wajah"),
    "pundak": ("Pundak", r"pundak|shoulder|bahu|punuk"),
    "badan": ("Badan", r"badan|body|flank|rusuk|torso|punggung|back"),
    "pinggul": ("Pinggul", r"pinggul|hip|rump|pantat|buttock|loin"),
    "perut": ("Perut", r"perut|belly|abdomen|stomach"),
}

# (kunci, label, peran, pola nama kolom)
CONCEPTS = [
    ("id", "Identitas / nomor urut", "id", r"^(no|nomor|num|number|id|kode|code|idx|index|urut|no\.?\s*urut|no\.?\s*sapi|id\s*sapi|ear\s*tag|eartag|tag|sampel|sample)$"),
    ("tanggal", "Tanggal", "id", r"tanggal|tgl|date|hari\s*ke"),
    ("ketinggian", "Ketinggian tempat", "faktor", r"ketinggian|altitude|elevasi|elevation|mdpl|dpl|zona\s*tinggi|lokasi\s*tinggi"),
    ("waktu", "Waktu pengamatan", "faktor", r"^(jam|waktu|time|sesi|session|shift|periode|pagi|musim|season)|jam\s*(pengamatan|observasi)|waktu\s*(pengamatan|observasi)"),
    ("kelompok", "Kelompok / perlakuan", "faktor", r"kelompok|group|perlakuan|treatment|jenis|breed|bangsa|ras|kandang|farm|peternakan|lokasi\s*(kandang|peternakan)|jenis\s*kelamin|sex|gender|umur\s*kelas"),
    ("suhu", "Suhu udara", "kovariat", r"suhu|temperatur|temperature|temp\b|°c|celsius"),
    ("kelembapan", "Kelembapan udara", "kovariat", r"kelembap|kelembab|humidity|\brh\b|humid"),
    ("total", "Total defek (gabungan lokasi)", "dependen", r"^(total|jumlah|sum|total\s*defek|defek\s*total|total\s*area)$"),
    ("berat", "Bobot / umur", "kovariat", r"bobot|berat|weight|\bbb\b|umur|age|usia"),
]

ROLE_LABEL = {
    "faktor": "Faktor (kelompok)",
    "kovariat": "Kovariat",
    "dependen": "Dependen (hasil)",
    "id": "Identitas — tidak dianalisis",
    "lain": "",
}

_DEFECT_WORD = re.compile(r"defek|luas|area|skor|score|nilai|cm|lesi|lesion|cacat|kerusakan|value", re.I)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def location_key(text: str) -> str | None:
    t = _norm(text).lower()
    for key, (_, pattern) in LOCATIONS.items():
        if re.search(pattern, t):
            return key
    return None


# ------------------------------------------------------------------
# 1. Angka kotor -> angka
# ------------------------------------------------------------------

# Awalan mata uang & satuan akhiran yang aman dibuang. Huruf lain (mis. "S1",
# "08:00", "A12") sengaja TIDAK dianggap angka supaya kode/jam tidak rusak.
_PREFIX = r"(?:rp\.?|idr|usd|\$|€)?"
_SUFFIX = (
    r"(?:%|persen|°\s*[cf]?|º\s*[cf]?|derajat|[cf]|cm2|cm²|cm|mm|km|m|kg|gr|mg|g|ml|l|ppm|mdpl|dpl|"
    r"ekor|hari|bulan|tahun|jam|menit|detik|meter|kali|x)?"
)
_MESSY = re.compile(rf"^\s*{_PREFIX}\s*(\(?[+-]?[\d][\d.,\s]*\)?)\s*{_SUFFIX}\s*$", re.I)


def parse_messy_number(value) -> float | None:
    """'27,5 °C' -> 27.5 ; '65%' -> 65 ; '1.234,5' -> 1234.5 ; '1,234.5' -> 1234.5."""

    if value is None:
        return None
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        return None if value != value else float(value)

    m = _MESSY.match(str(value).replace("\u00a0", " "))
    if not m:
        return None

    text = m.group(1).strip()
    neg = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(" ", "")

    if not re.fullmatch(r"[+-]?[\d.,]+", text):
        return None

    if "," in text and "." in text:
        # pemisah terakhir adalah desimal, yang lain ribuan
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and 1 <= len(parts[0].lstrip("+-")) <= 3 and parts[0].lstrip("+-") not in ("0", "00")):
            text = text.replace(",", "")  # 1,234 atau 1,234,567 -> ribuan
        else:
            text = text.replace(",", ".")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    elif text.count(".") == 1 and re.match(r"\s*(rp|idr)", str(value), re.I) and re.fullmatch(r"\d{1,3}\.\d{3}", text):
        text = text.replace(".", "")  # "Rp 2.000" = dua ribu rupiah

    try:
        number = float(text)
    except ValueError:
        return None

    return -number if neg else number


def _smart_numeric_columns(df: pd.DataFrame, changes: list[dict]) -> pd.DataFrame:
    for col in list(df.columns):
        series = df[col]
        if pd.api.types.is_numeric_dtype(series):
            continue

        present = [v for v in series if v is not None and not (isinstance(v, float) and v != v)]
        if len(present) < 3:
            continue

        parsed = [parse_messy_number(v) for v in present]
        ok = sum(p is not None for p in parsed)

        # cukup banyak yang terbaca sebagai angka, dan bukan kolom teks biasa
        if ok / len(present) < 0.85:
            continue

        values = [parse_messy_number(v) if v is not None else None for v in series]
        converted = pd.Series(values, index=series.index, dtype="float64")
        lost = int(converted.isna().sum() - series.isna().sum())

        # satuan yang dibuang, untuk dilaporkan
        units = sorted(
            {
                re.sub(r"[\d.,\-+\s]", "", str(v)).strip()
                for v in present
                if re.search(r"[^\d.,\-+\s]", str(v))
            }
        )[:3]

        df[col] = converted
        note = f"Kolom “{col}” dibaca sebagai angka"
        if units:
            note += f" (satuan {', '.join(units)} dibuang)"
        if lost > 0:
            note += f"; {lost} sel yang bukan angka dijadikan kosong"
        changes.append({"type": "angka", "column": col, "text": note + "."})

    return df


# ------------------------------------------------------------------
# 2. Nama kolom, 3. nilai kategori
# ------------------------------------------------------------------


def _tidy_headers(df: pd.DataFrame, changes: list[dict]) -> pd.DataFrame:
    renamed, seen = {}, set()

    for col in df.columns:
        new = _norm(col)
        base, i = new, 2
        while new in seen:
            new = f"{base}_{i}"
            i += 1
        seen.add(new)
        if new != col:
            renamed[col] = new

    if renamed:
        df = df.rename(columns=renamed)
        changes.append({"type": "nama", "column": None, "text": f"{len(renamed)} nama kolom dirapikan (spasi ganda/baris baru dihapus)."})

    return df


def _merge_category_variants(df: pd.DataFrame, changes: list[dict]) -> pd.DataFrame:
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_numeric_dtype(s):
            continue

        values = s.dropna().astype(str)
        if values.empty or values.nunique() > 60:
            continue

        groups: dict[str, list[str]] = {}
        for v in values.unique():
            groups.setdefault(_norm(v).casefold(), []).append(v)

        mapping, merged = {}, []
        counts = values.value_counts()
        for variants in groups.values():
            best = max(variants, key=lambda v: (v == _norm(v), not v.isupper() or len(v) <= 2, v[:1].isupper(), counts[v]))
            target = _norm(best)
            for v in variants:
                if v != target:
                    mapping[v] = target
            if len(variants) > 1:
                merged.append(target)

        if mapping:
            df[col] = s.map(lambda v: mapping.get(v, v) if isinstance(v, str) else v)
            if merged:
                changes.append({
                    "type": "kategori",
                    "column": col,
                    "text": f"Kolom “{col}”: penulisan berbeda digabung jadi satu kelompok ({', '.join(merged[:4])}).",
                })

    return df


# ------------------------------------------------------------------
# 4. Format panjang -> lebar
# ------------------------------------------------------------------


def _try_long_to_wide(df: pd.DataFrame, changes: list[dict]) -> pd.DataFrame:
    if len(df) < 6:
        return df

    loc_col = None
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_numeric_dtype(s):
            continue
        vals = s.dropna().astype(str)
        if vals.empty or vals.nunique() > 12:
            continue
        keys = [location_key(v) for v in vals.unique()]
        known = [k for k in keys if k]
        if len(set(known)) >= 2 and len(known) / len(keys) >= 0.8:
            loc_col = col
            break

    if loc_col is None:
        return df

    # kolom nilainya: numerik, namanya mirip "luas/skor/defek", bila tidak ada pilih numerik pertama
    nums = [c for c in df.columns if c != loc_col and pd.api.types.is_numeric_dtype(df[c])]
    if not nums:
        return df
    val_col = next((c for c in nums if _DEFECT_WORD.search(str(c))), nums[0])

    ids = [c for c in df.columns if c not in (loc_col, val_col)]

    work = df.copy()
    work["__loc"] = work[loc_col].map(lambda v: LOCATIONS[location_key(v)][0] if isinstance(v, str) and location_key(v) else v)
    work["__n"] = work.groupby(ids + ["__loc"], dropna=False).cumcount() if ids else work.groupby("__loc").cumcount()

    try:
        wide = work.pivot_table(index=ids + ["__n"], columns="__loc", values=val_col, aggfunc="first", dropna=False)
    except Exception:
        return df

    wide = wide.reset_index().drop(columns="__n")
    wide.columns.name = None
    order = [LOCATIONS[k][0] for k in LOCATIONS]
    cols = [c for c in wide.columns if c not in order] + [c for c in order if c in wide.columns]
    wide = wide[cols]

    # nama kolom id yang tidak lagi relevan tidak dipertahankan bila hanya satu nilai konstan
    changes.append({
        "type": "pivot",
        "column": loc_col,
        "text": (
            f"Data berformat panjang (kolom “{loc_col}” berisi nama lokasi, “{val_col}” berisi nilainya) "
            f"diubah menjadi format lebar: satu kolom per lokasi ({', '.join(c for c in order if c in wide.columns)}); "
            f"{len(df)} baris menjadi {len(wide)} pengamatan."
        ),
    })
    return wide


# ------------------------------------------------------------------
# 5. Pengenalan kolom
# ------------------------------------------------------------------


def _looks_like_id(name: str, s: pd.Series, n: int) -> bool:
    if n < 5 or s.isna().any():
        return False
    if s.nunique() != n:
        return False
    if pd.api.types.is_numeric_dtype(s):
        v = s.to_numpy(dtype=float)
        return bool(np.all(v == np.round(v)) and (np.all(np.diff(v) == 1) or re.search(r"\b(no|id|nomor|kode)\b", name.lower())))
    return bool(re.search(r"\b(no|id|nomor|kode|tag|sampel|sample)\b", name.lower())) or s.astype(str).str.len().between(1, 20).all() and n > 20 and s.nunique() == n


def detect_columns(df: pd.DataFrame) -> list[dict]:
    n = len(df)
    out = []

    for col in df.columns:
        s = df[col]
        name = str(col)
        low = _norm(name).lower()
        numeric = pd.api.types.is_numeric_dtype(s)
        uniq = int(s.nunique(dropna=True))
        can_factor = (not numeric) or 2 <= uniq <= MAX_FACTOR_LEVELS

        key, label, role = None, "", "lain"

        loc = location_key(low)
        if loc and numeric:
            key, label, role = f"lokasi_{loc}", f"Area defek — {LOCATIONS[loc][0]}", "dependen"
        else:
            for ckey, clabel, crole, pattern in CONCEPTS:
                if re.search(pattern, low):
                    key, label, role = ckey, clabel, crole
                    break

        # sesuaikan dengan tipe sebenarnya
        if role == "faktor" and not can_factor:
            role = "lain"
        if role in ("kovariat", "dependen") and not numeric:
            role = "faktor" if can_factor and uniq <= MAX_FACTOR_LEVELS else "lain"
        if role == "lain" and _looks_like_id(name, s, n):
            key, label, role = "id", "Identitas / nomor urut", "id"
        if role == "lain":
            if not numeric and 2 <= uniq <= MAX_FACTOR_LEVELS:
                label, role = "Kelompok (kategori)", "faktor"
            elif numeric and uniq >= 3:
                label, role = "Angka", "lain"

        out.append({
            "name": name,
            "concept": key,
            "label": label,
            "role": role,
            "role_label": ROLE_LABEL.get(role, ""),
        })

    return out


# ------------------------------------------------------------------
# 6. Kelengkapan data per metode
# ------------------------------------------------------------------


def readiness(df: pd.DataFrame, cols: list[dict]) -> dict:
    by_name = {c["name"]: c for c in cols}
    usable = [c for c in df.columns if by_name[str(c)]["role"] != "id"]

    is_num = lambda c: pd.api.types.is_numeric_dtype(df[c])
    # Faktor: kolom teks dengan >= 2 kelompok, atau kolom angka yang jelas berperan sebagai kode kelompok.
    factors = [
        c for c in usable
        if df[c].nunique(dropna=True) >= 2
        and ((not is_num(c) and df[c].nunique(dropna=True) <= 60) or (is_num(c) and by_name[str(c)]["role"] == "faktor"))
    ]
    pure_numeric = [c for c in usable if is_num(c) and by_name[str(c)]["role"] != "faktor"]
    n_num = len(pure_numeric)
    n_fac = len(factors)
    n_rows = len(df)

    def need(cond, msg):
        return None if cond else msg

    min_rows = need(n_rows >= 6, f"Baris data baru {n_rows}; sebaiknya minimal 6 pengamatan (idealnya ≥ 10 per kelompok).")

    FAC_MSG = ("Tambahkan kolom kelompok (misalnya Ketinggian: Rendah/Sedang/Tinggi, atau Waktu: Pagi/Siang/Sore) "
               "— atau buat kelompok dari kolom angka dengan tombol di bawah.")

    checks = [
        ("ANOVA", "1 variabel hasil (angka) + 1 kelompok",
         [need(n_num >= 1, "Tambahkan minimal 1 kolom hasil berupa angka (mis. luas defek Pipi)."), need(n_fac >= 1, FAC_MSG)]),
        ("ANCOVA", "1 hasil + kelompok + 1 kovariat (angka)",
         [need(n_num >= 2, "Butuh minimal 2 kolom angka: 1 hasil dan 1 kovariat (mis. Suhu atau Kelembapan)."), need(n_fac >= 1, FAC_MSG)]),
        ("MANOVA", "2+ variabel hasil (angka) + kelompok",
         [need(n_num >= 2, "Butuh minimal 2 kolom hasil berupa angka (mis. defek Pipi dan Perut)."), need(n_fac >= 1, FAC_MSG)]),
        ("MANCOVA", "2+ hasil + kelompok + kovariat",
         [need(n_num >= 3, "Butuh minimal 3 kolom angka: 2 hasil + 1 kovariat (mis. Suhu)."), need(n_fac >= 1, FAC_MSG)]),
        ("Regresi Linier", "1 hasil + 1+ prediktor (semuanya angka)",
         [need(n_num >= 2, "Butuh minimal 2 kolom angka: 1 hasil dan 1 prediktor.")]),
    ]

    methods = []
    for name, req, problems in checks:
        problems = [p for p in problems if p]
        if min_rows:
            problems.append(min_rows)
        methods.append({"method": name, "requirement": req, "ok": not problems, "missing": problems})

    return {
        "n_numeric": n_num,
        "n_factor": n_fac,
        "factor_candidates": [str(c) for c in factors],
        "numeric_candidates": [str(c) for c in pure_numeric],
        "methods": methods,
        "any_ok": any(m["ok"] for m in methods),
    }


def analyze_dataset(df: pd.DataFrame) -> dict:
    cols = detect_columns(df)
    return {"columns": cols, "readiness": readiness(df, cols)}


# ------------------------------------------------------------------
# Pintu masuk: ubah DataFrame mentah -> DataFrame siap analisis
# ------------------------------------------------------------------


def convert(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    changes: list[dict] = []
    df = df.copy()
    df = _tidy_headers(df, changes)
    df = _smart_numeric_columns(df, changes)
    df = _merge_category_variants(df, changes)
    df = _try_long_to_wide(df, changes)
    return df.reset_index(drop=True), changes


# ------------------------------------------------------------------
# Tambah data yang kurang: kelompok dari kolom angka
# ------------------------------------------------------------------

_LABELS = {
    2: ["Rendah", "Tinggi"],
    3: ["Rendah", "Sedang", "Tinggi"],
    4: ["Sangat rendah", "Rendah", "Tinggi", "Sangat tinggi"],
}


def make_group_column(df: pd.DataFrame, source: str, name: str, n_groups: int) -> pd.DataFrame:
    if source not in df.columns or not pd.api.types.is_numeric_dtype(df[source]):
        raise ValueError(f"Kolom '{source}' harus berupa angka.")
    if not 2 <= n_groups <= 5:
        raise ValueError("Jumlah kelompok harus 2 sampai 5.")
    name = _norm(name) or f"Kelompok_{source}"
    if name in df.columns:
        raise ValueError(f"Kolom bernama '{name}' sudah ada. Gunakan nama lain.")
    if df[source].nunique(dropna=True) < n_groups:
        raise ValueError(f"Kolom '{source}' hanya punya {df[source].nunique()} nilai berbeda, tidak cukup untuk {n_groups} kelompok.")

    labels = _LABELS.get(n_groups, [f"Kelompok {i + 1}" for i in range(n_groups)])
    cut = pd.qcut(df[source].rank(method="first"), q=n_groups, labels=labels)
    df = df.copy()
    df[name] = cut.astype(object).where(df[source].notna(), None)
    return df
