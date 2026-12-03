import json
import os


def _n(x, d=2):
    """Angka berformat Indonesia (koma desimal)."""
    if x is None:
        return "-"
    try:
        return f"{float(x):,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    except (TypeError, ValueError):
        return str(x)


def _p(p):
    if p is None:
        return "tidak tersedia"
    return "p < 0,001" if p < 0.001 else f"p = {_n(p, 3)}"


def _join(items, last="dan"):
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {last} " + items[-1]


def _eta_word(e):
    if e is None:
        return None
    return "kecil" if e < 0.06 else "sedang" if e < 0.14 else "besar"


def _concept(name: str) -> str | None:
    import re

    t = str(name).lower()
    if re.search(r"ketinggian|altitude|elevasi|mdpl", t):
        return "ketinggian"
    if re.search(r"waktu|jam|sesi|shift|periode|pagi|musim", t):
        return "waktu"
    if re.search(r"suhu|temperatur|temp\b", t):
        return "suhu"
    if re.search(r"kelembap|kelembab|humid|\brh\b", t):
        return "kelembapan"
    return None


_FACTOR_HINT = {
    "ketinggian": " Cek apakah kandang teduh, anginnya lancar, alasnya kering dan bersih, serta bebas dari lalat dan kutu.",
    "waktu": " Lakukan pengecekan dan penanganan pada waktu itu, dan jangan biarkan ternak berjemur di tempat terbuka pada jam tersebut.",
}
_COV_HINT = {
    "suhu": "beri naungan, pastikan air minum selalu tersedia, perbaiki ventilasi kandang, dan cek kulit ternak lebih sering saat cuaca panas",
    "kelembapan": "jaga alas kandang tetap kering, perbaiki saluran air dan sirkulasi udara, dan cek kulit ternak lebih sering saat udara lembap",
}


def _relation_notes(assumption_result) -> list[str]:
    """Pembacaan scatterplot hubungan antar variabel (aturan), dipakai bila AI tidak memberi."""

    for t in (assumption_result or {}).get("tests", []):
        viz = t.get("viz")
        if t.get("name") == "independensi_pengamatan" and isinstance(viz, dict) and viz.get("type") == "relations":
            notes = [viz.get("summary", "")]
            for p in viz.get("pairs", []):
                line = p["conclusion"] + (" " + p["result_link"] if p.get("result_link") else "")
                notes.append(line)
            return [n for n in notes if n]
    return []


def build_triage(facts: dict | None) -> list[dict]:
    """Tabel prioritas ternak berdasarkan sebaran data (kuartil), dihitung dari data, bukan dari AI."""

    out = []
    for dv, o in ((facts or {}).get("overall") or {}).items():
        q3, med = o.get("q3"), o.get("median")
        if q3 is None or med is None or q3 == med:
            continue
        out.append({
            "variable": dv,
            "levels": [
                {"level": "tinggi", "condition": f"{dv} sebesar {_n(q3)} atau lebih (termasuk 25% yang paling parah di ternak Anda)",
                 "action": "Periksa langsung dalam 1–2 hari. Foto dan catat ukuran lukanya, pisahkan atau awasi ternaknya, dan hubungi dokter hewan bila lukanya melebar atau bernanah."},
                {"level": "sedang", "condition": f"{dv} antara {_n(med)} dan {_n(q3)} (tingkat sedang)",
                 "action": "Cek seminggu sekali: ukur ulang lukanya dan bandingkan dengan sebelumnya. Naikkan jadi prioritas tinggi kalau makin besar pada dua kali pengecekan berturut-turut."},
                {"level": "rendah", "condition": f"{dv} di bawah {_n(med)} (relatif ringan)",
                 "action": "Cukup dicek rutin. Jaga kebersihan kandang dan cara perawatan seperti yang sekarang."},
            ],
        })
    return out[:3]


def build_actions_fallback(mancova_result, assumption_result, facts) -> list[dict]:
    """Skenario Jika-Maka dalam bahasa sehari-hari, ditujukan langsung kepada peternak."""

    facts = facts or {}
    actions = []
    effects = [e for e in mancova_result.get("effects", []) if e.get("effect_type") != "intercept"]
    dvs = mancova_result.get("dependent_vars") or []
    dv_text = _join(dvs) or "kelainan kulit"

    def add(priority, when, then, because):
        actions.append({"priority": priority, "when": when, "then": then, "because": because})

    # 1. pengelompokan (ketinggian, waktu, dsb.)
    for e in effects:
        if e.get("effect_type") != "factor":
            continue
        label, ok = e["effect_label"], e.get("significant")
        facs = [f for f in facts.get("factors", []) if f["factor"] == label and f.get("diff") is not None]
        if ok and facs:
            f = facs[0]
            top = next(g["mean"] for g in f["groups"] if g["label"] == f["top"])
            low = next(g["mean"] for g in f["groups"] if g["label"] == f["low"])
            pct = f" (lebih tinggi sekitar {_n(abs(f['diff_pct']), 0)}%)" if f.get("diff_pct") is not None else ""
            add("tinggi",
                f"Ternak Anda berada pada {label} “{f['top']}”",
                f"Utamakan pemeriksaan kulit ternak di {label} “{f['top']}”, karena di sana kondisinya paling berat. "
                f"Lihat apa yang berbeda dengan “{f['low']}” (yang paling ringan), lalu tiru cara perawatan di sana."
                + _FACTOR_HINT.get(_concept(label), " Cari tahu apa yang berbeda dalam cara merawat ternak di kedua kelompok itu."),
                f"Rata-rata {f['dv']} di “{f['top']}” sebesar {_n(top)}, sedangkan di “{f['low']}” hanya {_n(low)}{pct}. "
                "Bedanya cukup jelas dan bukan sekadar kebetulan.")
        elif not ok:
            add("pantau",
                f"Kalau Anda berencana mengatur ternak berdasarkan {label}",
                f"Tidak perlu. Pada data ini {label} belum terlihat membuat perbedaan, jadi fokuskan tenaga dan biaya pada hal lain yang sudah terbukti. "
                "Bila ingin lebih yakin, tambah data ternak yang dicatat.",
                f"Perbedaan antar {label} yang terlihat kemungkinan hanya kebetulan.")

    # 2. kondisi lingkungan (suhu, kelembapan, dsb.)
    rels = {}
    for c in facts.get("covariate_relations", []):
        rels.setdefault(c["cov"], []).append(c)
    for e in effects:
        if e.get("effect_type") != "covariate" or not e.get("significant"):
            continue
        label = e["effect_label"]
        c = next((x for x in rels.get(label, []) if x.get("r") is not None), None)
        if not c:
            continue
        up = c["r"] > 0
        hint = _COV_HINT.get(_concept(label), f"pantau {label} dan usahakan dikendalikan bila memungkinkan")
        slope = (f" Setiap {label} naik 1 satuan, {c['dv']} kira-kira {'naik' if c['slope'] > 0 else 'turun'} {_n(abs(c['slope']), 3)}."
                 if c.get("slope") else "")
        add("sedang",
            f"{label} sedang {'tinggi' if up else 'rendah'}",
            f"Sebaiknya {hint}." if up else f"Waspadai waktu atau area dengan {label} rendah: cek kulit ternak lebih sering di sana.",
            f"Makin {'tinggi' if up else 'rendah'} {label}, {c['dv']} cenderung makin besar.{slope}" if up
            else f"Makin rendah {label}, {c['dv']} cenderung makin besar.{slope}")

    # 3. bagian tubuh berisiko
    for r in (facts.get("risk_map") or []):
        if r.get("risk_level") == "high":
            add("tinggi",
                f"Ada kelainan kulit di bagian {r['location']}",
                f"Cek bagian {r['location']} lebih dulu setiap kali memeriksa ternak dan foto untuk dibandingkan. "
                "Kalau makin luas pada dua kali pengecekan berturut-turut, hubungi dokter hewan.",
                f"Rata-rata luas kelainan di {r['location']} sebesar {_n(r['mean_area_cm2'])} cm², jauh lebih besar daripada bagian tubuh lain.")

    # 4. kualitas data
    bad = [t["label"] for t in (assumption_result or {}).get("tests", []) if t.get("status") == "not_met"]
    if bad:
        add("pantau",
            "Kualitas data belum cukup rapi untuk dijadikan patokan",
            "Anggap hasil ini gambaran awal saja dan jangan ambil keputusan besar dulu, misalnya memindahkan ternak. "
            "Rapikan pencatatan, tambah jumlah ternak yang dicatat, lalu analisis ulang.",
            "Data belum memenuhi syarat analisis, sehingga hasilnya bisa kurang tepat.")

    if not any(a["priority"] in ("tinggi", "sedang") for a in actions):
        add("pantau",
            f"Kalau {dv_text} pada ternak mulai bertambah",
            "Belum ada hal yang terbukti jadi penyebabnya pada data ini. Pakai tabel urutan penanganan di bawah ini: tangani ternak berprioritas tinggi lebih dulu, dan tetap catat data setiap kunjungan.",
            "Belum ada perbedaan yang jelas pada data ini.")

    order = {"tinggi": 0, "sedang": 1, "pantau": 2}
    return sorted(actions, key=lambda a: order.get(a["priority"], 9))[:8]


class InterpretationService:
    """
    Interpretasi hasil analisis dalam bahasa awam. Menggunakan Generative AI
    bila GROQ_API_KEY diset; bila tidak, atau bila gagal, memakai
    narasi berbasis aturan yang sama detailnya (FR-09: hasil tetap tampil).
    """

    _GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
    _GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    _REQUEST_TIMEOUT_SECONDS = 45
    _MAX_TOKENS = 3000

    # ------------------------------------------------------------------
    @staticmethod
    def generate(mancova_result: dict, assumption_result: dict, facts: dict | None = None) -> dict:
        api_key = os.environ.get("GROQ_API_KEY")

        if not api_key:
            out = InterpretationService.generate_fallback(mancova_result, assumption_result, facts)
            out["source"] = "fallback_rule_based"
            out["fallback_reason"] = "GROQ_API_KEY tidak diset pada environment server."
            return InterpretationService._finish(out, mancova_result, assumption_result, facts)

        try:
            data = InterpretationService._call_groq(mancova_result, assumption_result, facts, api_key)
            out = InterpretationService._normalize(data)
            out["source"] = "generative_ai"
            return InterpretationService._finish(out, mancova_result, assumption_result, facts)
        except Exception as exc:
            out = InterpretationService.generate_fallback(mancova_result, assumption_result, facts)
            out["source"] = "fallback_rule_based"
            out["fallback_reason"] = f"Pemanggilan Generative AI gagal ({exc.__class__.__name__}): {exc}"
            return InterpretationService._finish(out, mancova_result, assumption_result, facts)

    @staticmethod
    def _finish(out, mancova_result, assumption_result, facts) -> dict:
        """Lengkapi hasil dengan bagian yang dijamin ada: triase (dari data), aksi, dan catatan plot residual."""

        out["triage"] = build_triage(facts)
        if not out.get("actions"):
            out["actions"] = build_actions_fallback(mancova_result, assumption_result, facts)
        if not out.get("relation_notes"):
            out["relation_notes"] = _relation_notes(assumption_result)
        return out

    # ------------------------------------------------------------------
    @staticmethod
    def _context(mancova_result, assumption_result, facts) -> dict:
        facts = facts or {}
        return {
            "metode": (mancova_result.get("method") or {}).get("code"),
            "jumlah_data": facts.get("n_rows"),
            "variabel_dependen": mancova_result.get("dependent_vars"),
            "faktor": mancova_result.get("independent_vars"),
            "kovariat": mancova_result.get("covariates"),
            "transformasi_data": mancova_result.get("transformations") or None,
            "efek": [
                {
                    "nama": e["effect_label"], "jenis": e["effect_type"],
                    "statistik_utama": e["statistic"], "p_value": e["p_value"],
                    "signifikan": e["significant"],
                    "eta_kuadrat_parsial": (facts.get("eta") or {}).get(e["effect_label"]),
                }
                for e in mancova_result.get("effects", []) if e.get("effect_type") != "intercept"
            ],
            "rata_rata_per_kelompok": [
                {
                    "faktor": f["factor"], "variabel": f["dv"],
                    "kelompok": [{"nama": g["label"], "n": g["n"], "rata_rata": g["mean"], "sd": g["sd"]} for g in f["groups"]],
                }
                for f in facts.get("factors", [])
            ],
            "hubungan_kovariat": facts.get("covariate_relations", []),
            "model_regresi": mancova_result.get("regression"),
            "uji_asumsi": [
                {
                    "nama": t["label"], "status": t["status"], "p_value": t.get("p_value"),
                    "keputusan": t.get("decision"),
                }
                for t in assumption_result.get("tests", [])
            ],
            "hubungan_variabel": [
                {
                    "x": p["x"], "y": p["y"], "jenis": p["kind"], "r": round(p["overall"]["r"], 3),
                    "p_value": round(p["overall"]["p"], 4), "kekuatan": p["strength"], "arah": p["direction"],
                    "saling_bergantung": p["dependent"], "kaitan_dengan_hasil": p.get("result_link"),
                }
                for t in assumption_result.get("tests", [])
                if t.get("name") == "independensi_pengamatan" and isinstance(t.get("viz"), dict)
                for p in t["viz"].get("pairs", [])
            ],
            "sebaran_defek_data": facts.get("overall"),
            "peta_risiko_bagian_tubuh": facts.get("risk_map"),
        }

    @staticmethod
    def build_prompt(mancova_result, assumption_result, facts=None) -> str:
        ctx = json.dumps(InterpretationService._context(mancova_result, assumption_result, facts), ensure_ascii=False, indent=1)
        return f"""Anda adalah pendamping analisis data untuk peternak, mahasiswa, dan peneliti yang TIDAK terbiasa membaca hasil uji statistik. Jelaskan hasil analisis di bawah ini serinci dan sejelas mungkin dalam Bahasa Indonesia yang sederhana.

ATURAN:
1. Gunakan HANYA angka yang ada pada DATA di bawah. Jangan mengarang angka, nama variabel, atau kesimpulan.
2. Hindari istilah teknis tanpa penjelasan. Bila memakai istilah (p-value, signifikan, kovariat, asumsi), jelaskan maknanya dengan kalimat sehari-hari.
3. Untuk setiap efek, tulis pola kalimat seperti: "Dari hasil analisis, <faktor> berpengaruh secara signifikan terhadap <variabel> (p ...). Artinya <makna sehari-hari>. Rata-rata <variabel> tertinggi pada <kelompok> (<angka>) dan terendah pada <kelompok> (<angka>), selisih <angka> atau sekitar <persen>%." Jika tidak signifikan, jelaskan bahwa perbedaan yang terlihat kemungkinan hanya kebetulan dan bukan bukti adanya pengaruh.
4. Untuk kovariat, jelaskan arah hubungan (makin tinggi X cenderung makin tinggi/rendah Y) hanya jika datanya tersedia, dan jelaskan bahwa kovariat dikendalikan agar pengaruh faktor utama lebih murni.
5. Jelaskan arti praktis bagi pengguna (apa yang sebaiknya diperhatikan atau dilakukan), tetapi jangan menyimpulkan sebab-akibat.
6. Jelaskan status uji asumsi secara awam. Jika ada asumsi yang tidak terpenuhi, jelaskan dampaknya terhadap kepercayaan hasil dan sarankan langkah (mis. transformasi data, periksa pencilan, tambah sampel).
7. Bila ada transformasi data, sebutkan bahwa uji dilakukan pada data yang sudah ditransformasi sedangkan rata-rata di atas dalam satuan asli.
8. Bila "metode" adalah Regresi Linier: kovariat adalah PREDIKTOR (bukan pengendali). Jelaskan R² (berapa persen keragaman variabel dependen yang dijelaskan model), arti koefisien b (perubahan variabel dependen per kenaikan 1 satuan prediktor, prediktor lain tetap), arah hubungan, dan prediktor mana yang signifikan. Jangan menyebut faktor, kelompok, atau post-hoc.
9. REKOMENDASI AKSI (penting): pembaca utama adalah PETERNAK di lapangan, bukan peneliti. Jadi jangan berhenti pada deskripsi; tulis \"actions\" berupa 4-8 skenario berpola JIKA-MAKA yang konkret dan bisa langsung dikerjakan peternak sendiri, diurutkan dari prioritas tertinggi. Setiap skenario: \"priority\" (tinggi/sedang/pantau), \"when\" (situasi yang bisa dilihat atau dialami peternak di kandang, memakai kelompok/angka dari DATA), \"then\" (tindakan yang dilakukan peternak: apa, di mana, seberapa sering; 1-2 kalimat pendek), \"because\" (SATU kalimat alasan sederhana; boleh menyebut angka rata-rata). BAHASA untuk actions: tulis seperti sesama peternak yang saling memberi saran, dengan kata sehari-hari dan kalimat pendek. DILARANG memakai istilah statistik di \"when\", \"then\", dan \"because\" (p-value, nilai p, signifikan, kovariat, faktor, asumsi, korelasi, koefisien, r, uji, H0, variabel dependen). Gantilah: \"signifikan\" jadi \"bedanya jelas, bukan kebetulan\"; \"tidak signifikan\" jadi \"belum terlihat bedanya\"; kovariat/faktor cukup disebut dengan nama aslinya (mis. suhu, ketinggian kandang). Contoh nada yang diinginkan: when \"Kalau kandang Anda berada di ketinggian rendah\", then \"Periksa kulit ternak di sana lebih dulu, pastikan kandang teduh dan alasnya kering.\", because \"Rata-rata luas lukanya paling besar di sana (12,5 cm², dibanding 7,1 cm² di tempat lain).\" Gunakan \"sebaiknya/pertimbangkan\", jangan mendiagnosis penyakit; untuk kondisi parah sarankan menghubungi dokter hewan. Jangan menyarankan tindakan yang tidak punya dasar pada DATA. Bila suatu hal belum terbukti berpengaruh, katakan dengan kata sederhana bahwa hal itu tidak perlu dijadikan dasar keputusan.
10. "relation_notes": jelaskan dengan bahasa awam apa yang ditunjukkan scatterplot hubungan antar variabel yang dipilih (lihat "hubungan_variabel"): pasangan mana yang saling bergantung (r, arah, kekuatan) dan mana yang saling bebas, lalu KAITKAN dengan hasil analisis (misalnya kovariat yang berhubungan kuat dan signifikan pada hasil, atau hubungan yang ada tetapi tidak signifikan setelah faktor lain dikendalikan). Satu-dua kalimat per pasangan penting, maksimal 6 butir. Bila ada pasangan kovariat dengan |r| ≥ 0,8, peringatkan multikolinearitas.
11. Jawab HANYA dengan satu objek JSON valid (tanpa teks lain, tanpa markdown) dengan bentuk:
{{
  "narrative": "ringkasan 3-5 kalimat: apa yang diuji, hasil utamanya, dan kesimpulannya",
  "findings": [{{"effect": "<nama efek persis seperti pada DATA>", "title": "judul singkat", "explanation": "penjelasan rinci 3-6 kalimat", "significant": true}}],
  "practical": ["saran praktis 1", "saran praktis 2"],
  "actions": [{{"priority": "tinggi", "when": "Jika ...", "then": "Maka ...", "because": "dasar dari analisis"}}],
  "relation_notes": ["pembacaan scatterplot 1", "pembacaan scatterplot 2"],
  "assumption_summary": "penjelasan awam tentang uji asumsi dan dampaknya",
  "next_steps": ["langkah lanjutan 1", "langkah lanjutan 2"],
  "caveat": "catatan kehati-hatian atau null"
}}

DATA:
{ctx}
"""

    @staticmethod
    def _call_groq(mancova_result, assumption_result, facts, api_key) -> dict:
        import httpx

        prompt = InterpretationService.build_prompt(mancova_result, assumption_result, facts)

        response = httpx.post(
            InterpretationService._GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": InterpretationService._GROQ_MODEL,
                "max_tokens": InterpretationService._MAX_TOKENS,
                "temperature": 0.3,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=InterpretationService._REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()

        choices = response.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if not text:
            raise ValueError("Respons Generative AI tidak memuat teks.")

        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Respons Generative AI bukan JSON.")
        return json.loads(text[start:end + 1])

    @staticmethod
    def _normalize(data: dict) -> dict:
        def s(v, limit=1500):
            return str(v).strip()[:limit] if v else ""

        findings = []
        for f in (data.get("findings") or [])[:12]:
            if isinstance(f, dict) and f.get("explanation"):
                findings.append({
                    "effect": s(f.get("effect"), 200),
                    "title": s(f.get("title"), 200),
                    "explanation": s(f.get("explanation"), 2500),
                    "significant": bool(f.get("significant")),
                })
        if not findings and not data.get("narrative"):
            raise ValueError("Isi JSON dari Generative AI tidak lengkap.")

        actions = []
        for a in (data.get("actions") or [])[:8]:
            if isinstance(a, dict) and a.get("then"):
                pr = str(a.get("priority", "")).lower().strip()
                actions.append({
                    "priority": pr if pr in ("tinggi", "sedang", "pantau") else "sedang",
                    "when": s(a.get("when"), 400), "then": s(a.get("then"), 700), "because": s(a.get("because"), 400),
                })

        caveat = data.get("caveat")
        return {
            "actions": actions,
            "relation_notes": [s(x, 700) for x in (data.get("relation_notes") or []) if x][:8],
            "narrative": s(data.get("narrative"), 2500),
            "findings": findings,
            "practical": [s(x, 600) for x in (data.get("practical") or []) if x][:8],
            "assumption_summary": s(data.get("assumption_summary"), 2000),
            "next_steps": [s(x, 600) for x in (data.get("next_steps") or []) if x][:8],
            "caveat": s(caveat, 1200) if caveat and str(caveat).lower() != "null" else None,
            "highlights": [f["title"] for f in findings if f["title"]],
            "assumption_caveat": s(caveat, 1200) if caveat and str(caveat).lower() != "null" else None,
        }

    # ------------------------------------------------------------------
    # Narasi berbasis aturan (tanpa AI), memakai fakta data sebenarnya
    # ------------------------------------------------------------------
    @staticmethod
    def generate_fallback(mancova_result: dict, assumption_result: dict, facts: dict | None = None) -> dict:
        facts = facts or {}
        method = (mancova_result.get("method") or {}).get("code", "Analisis")
        dvs = mancova_result.get("dependent_vars") or []
        ivs = mancova_result.get("independent_vars") or []
        cvs = mancova_result.get("covariates") or []
        dv_text = _join(dvs) or "variabel dependen"
        n_rows = facts.get("n_rows")
        eta = facts.get("eta") or {}
        transformations = mancova_result.get("transformations") or {}

        effects = [e for e in mancova_result.get("effects", []) if e.get("effect_type") != "intercept"]
        sig = [e for e in effects if e.get("significant")]

        factor_facts = {}
        for f in facts.get("factors", []):
            factor_facts.setdefault(f["factor"], []).append(f)
        cov_facts = {}
        for c in facts.get("covariate_relations", []):
            cov_facts.setdefault(c["cov"], []).append(c)

        findings, practical = [], []
        reg = mancova_result.get("regression")

        for e in effects:
            label, kind, p, ok = e["effect_label"], e["effect_type"], e.get("p_value"), e.get("significant")
            parts = []

            if kind == "factor":
                title = (f"{label} berpengaruh nyata terhadap {dv_text}" if ok
                         else f"{label} belum terbukti berpengaruh terhadap {dv_text}")
                if ok:
                    parts.append(
                        f"Dari hasil analisis, faktor {label} berpengaruh secara signifikan terhadap {dv_text} ({_p(p)}, "
                        "lebih kecil dari batas 0,05). Artinya, perbedaan antar kategori "
                        f"{label} sangat kecil kemungkinannya terjadi hanya karena kebetulan.")
                else:
                    parts.append(
                        f"Dari hasil analisis, faktor {label} tidak menunjukkan pengaruh yang signifikan terhadap {dv_text} "
                        f"({_p(p)}, lebih besar dari batas 0,05). Perbedaan yang terlihat antar kategori kemungkinan hanya kebetulan, "
                        "bukan bukti adanya pengaruh nyata.")

                for f in factor_facts.get(label, [])[:3]:
                    if f["diff"] is None:
                        continue
                    pct = f" atau sekitar {_n(abs(f['diff_pct']), 1)}% dari kategori terendah" if f.get("diff_pct") is not None else ""
                    parts.append(
                        f"Pada {f['dv']}, rata-rata tertinggi ada pada kategori {f['top']} "
                        f"({_n(next(g['mean'] for g in f['groups'] if g['label'] == f['top']))}) dan terendah pada kategori "
                        f"{f['low']} ({_n(next(g['mean'] for g in f['groups'] if g['label'] == f['low']))}); selisihnya {_n(f['diff'])}{pct}.")
                    if ok:
                        practical.append(
                            f"Prioritaskan pemantauan pada kategori {f['top']} untuk {label}, karena rata-rata {f['dv']} paling tinggi di sana.")

                e_eta = eta.get(label)
                if e_eta is not None and ok:
                    parts.append(f"Besar pengaruhnya tergolong {_eta_word(e_eta)} (η² parsial = {_n(e_eta, 3)}), "
                                 f"yaitu sekitar {_n(e_eta * 100, 1)}% keragaman data dijelaskan oleh {label}.")
                if ok:
                    parts.append("Uji ini hanya menyatakan bahwa ada perbedaan; untuk mengetahui pasangan kategori mana yang "
                                 "berbeda diperlukan uji lanjut (post-hoc).")
                else:
                    parts.append("Ini bukan berarti pasti tidak ada pengaruh: jumlah data yang terbatas dapat membuat pengaruh kecil tidak terdeteksi.")

            elif kind == "covariate" and reg:
                coef = next((c for c in reg["coefficients"] if c["term"] == label), None)
                title = (f"{label} berpengaruh nyata terhadap {dv_text}" if ok
                         else f"{label} belum terbukti berpengaruh terhadap {dv_text}")
                if coef:
                    arah = "naik" if coef["estimate"] > 0 else "turun"
                    parts.append(
                        f"Dari hasil regresi, prediktor {label} " + ("berpengaruh signifikan" if ok else "tidak berpengaruh signifikan")
                        + f" terhadap {dv_text} ({_p(p)}). Setiap kenaikan 1 satuan {label}, "
                        f"{dv_text} diperkirakan {arah} sekitar {_n(abs(coef['estimate']), 3)} satuan, dengan prediktor lain dianggap tetap "
                        f"(rentang kepercayaan 95%: {_n(coef['ci_low'], 3)} sampai {_n(coef['ci_high'], 3)}).")
                    if coef.get("beta") is not None:
                        parts.append(f"Koefisien terstandar (beta) = {_n(coef['beta'], 3)}; makin besar nilai mutlaknya, makin kuat pengaruh relatif prediktor ini.")
                    if not ok:
                        parts.append("Pengaruh yang tampak kemungkinan hanya kebetulan; jumlah data yang terbatas dapat menyembunyikan pengaruh kecil.")
                if ok:
                    practical.append(f"Pantau {label}: perubahannya berkaitan dengan perubahan {dv_text}.")

            elif kind == "covariate":
                title = (f"Kovariat {label} berpengaruh nyata terhadap {dv_text}" if ok
                         else f"Kovariat {label} belum terbukti berpengaruh")
                parts.append(
                    f"Kovariat adalah variabel pengganggu yang dikendalikan agar pengaruh faktor utama lebih murni. "
                    f"Hasilnya, {label} " + (f"berpengaruh signifikan ({_p(p)})." if ok else f"tidak berpengaruh signifikan ({_p(p)})."))
                for c in cov_facts.get(label, [])[:2]:
                    if c.get("r") is None:
                        continue
                    arah = "positif" if c["r"] > 0 else "negatif"
                    cenderung = "tinggi" if c["r"] > 0 else "rendah"
                    kuat = "lemah" if abs(c["r"]) < 0.3 else "sedang" if abs(c["r"]) < 0.6 else "kuat"
                    parts.append(
                        f"Hubungannya dengan {c['dv']} bersifat {arah} dan {kuat} (r = {_n(c['r'])}): makin tinggi {label}, "
                        f"{c['dv']} cenderung makin {cenderung}.")
                if ok:
                    practical.append(f"Pantau dan, bila memungkinkan, kendalikan {label} di lapangan karena memengaruhi {dv_text}.")

            else:  # interaksi
                title = f"Interaksi {label} " + ("signifikan" if ok else "tidak signifikan")
                parts.append(
                    (f"Pengaruh gabungan {label} signifikan ({_p(p)}): pengaruh satu faktor berbeda tergantung level faktor lainnya, "
                     "sehingga keduanya tidak boleh dibaca terpisah.") if ok else
                    f"Tidak ada bukti bahwa pengaruh {label} saling bergantung ({_p(p)}).")

            findings.append({"effect": label, "title": title, "explanation": " ".join(parts), "significant": bool(ok)})

        # ---- ringkasan ----
        what = []
        if reg:
            what.append(f"prediktor {_join(cvs)}")
        elif ivs:
            what.append(f"faktor {_join(ivs)}")
        if cvs and not reg:
            what.append(f"kovariat {_join(cvs)}")
        narrative = (
            f"Analisis {method} dilakukan pada {_n(n_rows, 0) if n_rows else 'seluruh'} data untuk menguji pengaruh {_join(what)} terhadap {dv_text}. "
        )
        if reg:
            narrative += (
                f"Model menjelaskan sekitar {_n(reg['r_squared'] * 100, 1)}% keragaman {dv_text} (R² = {_n(reg['r_squared'], 3)}; "
                f"R² disesuaikan = {_n(reg['adj_r_squared'], 3)}), dan model secara keseluruhan "
                + ("signifikan" if reg.get("significant") else "tidak signifikan") + f" ({_p(reg.get('f_p_value'))}). ")
        if effects:
            if sig:
                narrative += (f"Dari {len(effects)} efek yang diuji, {len(sig)} berpengaruh signifikan: "
                              f"{_join([e['effect_label'] for e in sig])}. ")
            else:
                narrative += f"Dari {len(effects)} efek yang diuji, tidak ada yang menunjukkan pengaruh signifikan pada taraf 5%. "
        if transformations:
            narrative += ("Uji dilakukan pada data yang ditransformasi (" +
                          ", ".join(f"{k}: {v['label']}" for k, v in transformations.items()) +
                          "), sedangkan rata-rata di bawah memakai satuan asli. ")

        # ---- asumsi ----
        tests = assumption_result.get("tests", [])
        met = [t for t in tests if t["status"] == "met"]
        bad = [t for t in tests if t["status"] == "not_met"]
        manual = [t for t in tests if t["status"] in ("info", "not_evaluated")]
        if reg:
            asum = ""
            bad = []
        else:
          asum = (f"Dari {len(tests)} asumsi, {len(met)} terpenuhi"
                  + (f", {len(bad)} tidak terpenuhi" if bad else "")
                  + (f", dan {len(manual)} tidak diuji otomatis (perlu dinilai dari cara pengambilan data)" if manual else "") + ". ")
          if bad:
              asum += (f"Asumsi yang tidak terpenuhi ({_join([t['label'] for t in bad])}) membuat hasil perlu dibaca lebih hati-hati karena "
                       "angka p-value bisa kurang akurat. Anda dapat mencoba transformasi data pada halaman Uji Asumsi lalu menguji ulang.")
          elif met:
              asum += "Karena asumsi yang dapat diuji terpenuhi, hasil di atas dapat dipercaya lebih yakin."

        caveat = None if assumption_result.get("assumptions_met", False) else (
            assumption_result.get("warning_message")
            or f"Satu atau lebih asumsi {method} tidak terpenuhi sehingga hasil perlu ditafsirkan dengan hati-hati.")

        # ---- langkah lanjut ----
        steps = []
        if bad:
            steps.append("Coba transformasi data (log, akar kuadrat, atau Box-Cox) pada halaman Uji Asumsi, lalu lihat apakah asumsi menjadi terpenuhi.")
            steps.append("Periksa pencilan (nilai ekstrem) pada data; pastikan bukan kesalahan input.")
        if any(f.get("significant") and len(next((g["groups"] for g in facts.get("factors", []) if g["factor"] == f["effect"]), [])) >= 3 for f in findings):
            steps.append("Lakukan uji lanjut (misalnya Tukey) untuk mengetahui pasangan kategori mana yang berbeda nyata.")
        if not sig:
            steps.append("Pertimbangkan menambah jumlah data atau menyertakan variabel lain yang relevan.")
        steps.append("Padukan hasil ini dengan pengetahuan lapangan; hasil statistik menunjukkan pola pada data, bukan bukti sebab-akibat.")

        if not practical:
            practical.append("Belum ada faktor yang terbukti berpengaruh pada data ini, sehingga belum ada prioritas khusus yang dapat disarankan." if not sig
                             else "Gunakan temuan di atas sebagai dasar menentukan area yang perlu dipantau lebih dulu.")

        return {
            "narrative": narrative.strip(),
            "findings": findings,
            "practical": list(dict.fromkeys(practical))[:6],
            "assumption_summary": asum.strip(),
            "next_steps": steps,
            "caveat": caveat,
            "highlights": [f["title"] for f in findings],
            "assumption_caveat": caveat,
        }
