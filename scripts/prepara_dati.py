"""Prepara i dati della mappa in lavoro/data/ (in chiaro, mai salvati nel repository).

Fonti in fonti/ (non nel repository):
  sezioni_2022.geojson   poligoni delle sezioni (Voronoi sui civici dello stradario 2022)
  Sedi_2022.csv          sede di votazione di ogni sezione (Comune di Milano)
  Str_2022.csv           stradario elettorale 2022 (civico -> sezione)
  odonimi_anncsu.csv     nome completo delle vie (ANNCSU), per la ricerca
  Camera2022_C*.csv      voti Camera 2022 per sezione

  python scripts/prepara_dati.py
  python scripts/cifra.py sigilla
"""
import gzip
import json
import os
import re

import geopandas as gpd
import pandas as pd
import shapely

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "fonti")
OUT = os.path.join(ROOT, "lavoro", "data")


def rd(name):
    return pd.read_csv(os.path.join(SRC, name), sep=";", dtype=str, keep_default_na=False)


def save(path, obj):
    full = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    return os.path.getsize(full)


# ---------------------------------------------------------------- territorio (geografia 2022)
sedi_csv = rd("Sedi_2022.csv")
sedi_csv["sez"] = sedi_csv.Sezione.astype(int)
sedi_csv["nome"] = sedi_csv.Sede.str.strip().str.replace(r"\s+", " ", regex=True)
first = sedi_csv.groupby("nome").sez.min().sort_values()
sede_id = {n: i + 1 for i, n in enumerate(first.index)}
sedi_csv["sede"] = sedi_csv.nome.map(sede_id)

gs = gpd.read_file(os.path.join(SRC, "sezioni_2022.geojson"))[["SEZIONE", "MUNICIPIO", "COLL_CAM", "COLL_SEN", "geometry"]]
gs = gs.rename(columns={"SEZIONE": "sez"})
gs = gs.merge(sedi_csv[["sez", "sede"]], on="sez", how="left")
assert gs.sede.notna().all()

# semplificazione che conserva i confini condivisi (niente fessure tra sezioni)
m = gs.to_crs(32632)
m["geometry"] = shapely.coverage_simplify(m.geometry.values, tolerance=2.5, simplify_boundary=True)
m["geometry"] = m.geometry.make_valid()
sedi_geo = m.assign(geometry=m.geometry.buffer(0.01)).dissolve("sede").reset_index()[["sede", "geometry"]]
sedi_geo["geometry"] = sedi_geo.geometry.buffer(-0.01)
gs = m.to_crs(4326)
sedi_geo = sedi_geo.to_crs(4326)
for g in (gs, sedi_geo):
    g["geometry"] = g.geometry.set_precision(1e-5)


def fc(gdf, props):
    feats = []
    for _, r in gdf.iterrows():
        feats.append({"type": "Feature", "id": int(r[props[0]]),
                      "properties": {p: int(r[p]) for p in props},
                      "geometry": shapely.geometry.mapping(r.geometry)})
    return {"type": "FeatureCollection", "features": feats}


n = save("geo.json", {"sezioni": fc(gs, ["sez", "sede"]), "sedi": fc(sedi_geo, ["sede"])})
print("geo.json", round(n / 1e6, 2), "MB")

attr = gs.set_index("sez")[["MUNICIPIO", "COLL_CAM", "COLL_SEN"]]
sezioni = {}
for _, r in sedi_csv.iterrows():
    s = r.sez
    a = attr.loc[s] if s in attr.index else None
    sezioni[str(s)] = {"sede": int(r.sede), "mun": int(r.Municipio), "cam": int(r.CollCam_UNI),
                       "sen": int(r.CollSen_UNI), "poly": a is not None}
sedi = {}
for n_, sid in sede_id.items():
    ss = sorted(int(x) for x in sedi_csv[sedi_csv.sede == sid].sez)
    sedi[str(sid)] = {"nome": n_, "sezioni": ss,
                      "poly": bool((sedi_geo.sede == sid).any())}
save("territorio.json", {"sezioni": sezioni, "sedi": sedi,
                         "nota": "Geografia del 2022: stradario delle politiche del 25 settembre 2022."})
print("sedi", len(sedi), "sezioni", len(sezioni))

# ---------------------------------------------------------------- indirizzi per la ricerca
st = rd("Str_2022.csv")
od = pd.read_csv(os.path.join(SRC, "odonimi_anncsu.csv"), dtype=str).set_index("codvia").nome
vie = {}
for cod, g in st.groupby("CodVia"):
    c = cod.lstrip("0")
    abbr = (g.Area.iloc[0] + " " + g.Via.iloc[0]).strip()
    full = od.get(c, "")
    civ = []
    for _, r in g.iterrows():
        b = r.Barrato.strip().upper()
        if b.isdigit():
            b = "/" + str(int(b))
        civ.append(f"{int(r.Civico)}{b}:{int(r.Sezione)}")
    vie[c] = {"n": full or abbr, "a": abbr, "c": ",".join(civ)}
n = save("indirizzi.json", vie)
print("indirizzi.json", round(n / 1e6, 2), "MB", len(vie), "vie,", len(st), "civici,",
      sum(1 for v in vie.values() if v["n"] == v["a"]), "senza nome ANNCSU")

# ---------------------------------------------------------------- elezioni
COLORI = {"FDI": "#1d4e9e", "LEGA": "#1f8a3b", "FI": "#2f97d8", "NOIMOD": "#5a7fc0", "PD": "#d6332b",
          "AVS": "#6aa431", "PIUEU": "#c2187a", "IMPCIV": "#7c5cc4", "M5S": "#e3a608", "AZ_IV": "#16a3b5",
          "UP": "#9b1c22", "ITXIT": "#6d6d6d", "ISP": "#8a6a45", "VITA": "#8f8f8f", "MASTEL": "#a3a3a3"}


def camera2022():
    v = pd.concat([pd.read_csv(os.path.join(SRC, f"Camera2022_C{c}.csv"), sep=";") for c in (7, 8, 9)])
    assert not v.Sezione.duplicated().any()
    liste = [
        ("FDI", "FRATELLI D'ITALIA CON GIORGIA", "Fratelli d'Italia"),
        ("LEGA", "LEGA PER SALVINI PREMIER", "Lega"),
        ("FI", "FORZA ITALIA", "Forza Italia"),
        ("NOIMOD", "NOI MODERATI/LUPI - TOTI - BRU", "Noi Moderati"),
        ("PD", "PARTITO DEMOCRATICO - ITALIA D", "Partito Democratico"),
        ("AVS", "ALLEANZA VERDI E SINISTRA", "Alleanza Verdi e Sinistra"),
        ("PIUEU", "+EUROPA", "+Europa"),
        ("IMPCIV", "IMPEGNO CIVICO LUIGI DI MAIO -", "Impegno Civico"),
        ("M5S", "MOVIMENTO 5 STELLE", "Movimento 5 Stelle"),
        ("AZ_IV", "AZIONE - ITALIA VIVA - CALENDA", "Azione - Italia Viva"),
        ("UP", "UNIONE POPOLARE CON DE MAGISTR", "Unione Popolare"),
        ("ITXIT", "ITALEXIT PER L'ITALIA", "Italexit"),
        ("ISP", "ITALIA SOVRANA E POPOLARE", "Italia Sovrana e Popolare"),
        ("VITA", "VITA", "Vita"),
        ("MASTEL", "MASTELLA NOI DI CENTRO EUROPEI", "Noi di Centro"),
    ]
    base = [("ELETTORI", "Elettori"), ("VOTANTI", "Votanti"), ("VALIDI", "Validi"), ("NONVALIDI", "Non validi"),
            ("SOLOUNI", "Voti solo candidato uninominale")]
    src = {"ELETTORI": "Elettori", "VOTANTI": "Votanti", "VALIDI": "Validi", "NONVALIDI": "Non validi",
           "SOLOUNI": "Voti solo candidato uninominale", **{k: s for k, s, _ in liste}}
    cols = [k for k, _ in base] + [k for k, _, _ in liste]
    assert (v[[s for _, s, _ in liste]].sum(axis=1) == v.Validi).all()
    rows = {str(int(r.Sezione)): [int(r[src[c]]) for c in cols] for _, r in v.iterrows()}

    ind = [{"id": "AFF", "gruppo": "Partecipazione", "label": "Affluenza", "tipo": "quota",
            "num": ["VOTANTI"], "den": ["ELETTORI"], "colore": "#4b4b8f",
            "nota": "Votanti su elettori. Nei seggi speciali (ospedali, carceri) gli elettori iscritti sono zero."}]
    for k, _, nome in liste:
        ind.append({"id": k, "gruppo": "Liste", "label": nome, "tipo": "quota", "num": [k], "den": ["VALIDI"],
                    "colore": COLORI[k]})
    CDX, CSX = ["FDI", "LEGA", "FI", "NOIMOD"], ["PD", "AVS", "PIUEU", "IMPCIV"]
    ind += [
        {"id": "CDX", "gruppo": "Coalizioni", "label": "Centrodestra", "tipo": "quota", "num": CDX, "den": ["VALIDI"],
         "colore": "#1d4e9e", "nota": "FdI + Lega + Forza Italia + Noi Moderati"},
        {"id": "CSX", "gruppo": "Coalizioni", "label": "Centrosinistra", "tipo": "quota", "num": CSX, "den": ["VALIDI"],
         "colore": "#c62828", "nota": "PD + AVS + +Europa + Impegno Civico"},
        {"id": "CSXM5S", "gruppo": "Coalizioni", "label": "Centrosinistra + M5S", "tipo": "quota",
         "num": CSX + ["M5S"], "den": ["VALIDI"], "colore": "#b4421f"},
        {"id": "DCSX", "gruppo": "Distacchi", "label": "Centrosinistra − centrodestra", "tipo": "distacco",
         "num": CSX, "num2": CDX, "den": ["VALIDI"], "pos": "Csx", "neg": "Cdx",
         "nota": "Punti percentuali sui voti validi: positivo = avanti il centrosinistra"},
        {"id": "DCSXM", "gruppo": "Distacchi", "label": "(Centrosinistra + M5S) − centrodestra", "tipo": "distacco",
         "num": CSX + ["M5S"], "num2": CDX, "den": ["VALIDI"], "pos": "Csx+M5S", "neg": "Cdx",
         "nota": "Punti percentuali sui voti validi: positivo = avanti centrosinistra + M5S"},
    ]
    return {"id": "camera2022", "titolo": "Politiche 2022 · Camera", "data": "2022-09-25",
            "descrizione": "Camera dei deputati, voti di lista (proporzionale), 25 settembre 2022",
            "fonte": "Comune di Milano, open data elettorali", "geografia": "2022",
            "colonne": cols, "etichette": dict(base + [(k, n) for k, _, n in liste]),
            "liste": [{"k": k, "nome": n, "colore": COLORI[k]} for k, _, n in liste],
            "voti": rows, "indicatori": ind, "predefinito": "FDI",
            "barre": {"titolo": "Voti di lista", "den": "VALIDI", "unita": "validi",
                      "voci": [{"k": k, "nome": n, "colore": COLORI[k]} for k, _, n in liste]}}


def regionali2023_pref_fdi():
    v = pd.read_csv(os.path.join(SRC, "Regionali2023_Pref_FDI.csv"), sep=";")
    assert not v.Sezione.duplicated().any() and (v.Lista == "Fratelli D'Italia").all()
    cand = list(v.columns[10:])
    code = {c: re.sub(r"[^A-Z]", "", c.split()[0])[:8] + "_" + c.split()[-1][:1] for c in cand}
    code["FORTE MATTEO"] = "FORTE"
    assert len(set(code.values())) == len(cand)
    v["TOT"] = v[cand].sum(axis=1)
    cols = ["TOT"] + [code[c] for c in cand]
    rows = {str(int(r.Sezione)): [int(r.TOT)] + [int(r[c]) for c in cand] for _, r in v.iterrows()}

    def nome(c):
        return " ".join(w.capitalize() for w in c.split())
    order = v[cand].sum().sort_values(ascending=False).index
    ind = [
        {"id": "FORTE_N", "gruppo": "Matteo Forte", "label": "Matteo Forte · preferenze (voti)", "tipo": "conteggio",
         "num": ["FORTE"], "colore": "#1d4e9e", "nota": "Numero di preferenze ricevute da Matteo Forte."},
        {"id": "FORTE_Q", "gruppo": "Matteo Forte", "label": "Matteo Forte · quota sulle preferenze FdI", "tipo": "quota",
         "num": ["FORTE"], "den": ["TOT"], "colore": "#1d4e9e",
         "nota": "Preferenze a Forte su tutte le preferenze espresse per i candidati FdI nella sede/sezione."},
        {"id": "TOT_N", "gruppo": "Totale FdI", "label": "Totale preferenze FdI (voti)", "tipo": "conteggio",
         "num": ["TOT"], "colore": "#1d4e9e"},
    ]
    for c in order:
        if code[c] == "FORTE":
            continue
        ind.append({"id": code[c] + "_N", "gruppo": "Altri candidati · voti", "label": nome(c), "tipo": "conteggio",
                    "num": [code[c]], "colore": "#3b6fb6"})
    for c in order:
        if code[c] == "FORTE":
            continue
        ind.append({"id": code[c] + "_Q", "gruppo": "Altri candidati · quota sulle preferenze FdI", "label": nome(c),
                    "tipo": "quota", "num": [code[c]], "den": ["TOT"], "colore": "#3b6fb6"})
    return {"id": "regionali2023_pref_fdi", "titolo": "Regionali 2023 · Preferenze FdI", "data": "2023-02-12",
            "descrizione": "Regionali Lombardia 12-13 febbraio 2023, preferenze ai candidati di Fratelli d'Italia",
            "fonte": "Comune di Milano, open data elettorali", "geografia": "2022",
            "nota_geo": "Sezioni e sedi del 2023 coincidono con quelle del 2022 (cambia solo il civico della sede di via Vincenzo Russo, da 23 a 27).",
            "colonne": cols, "etichette": {"TOT": "Totale preferenze FdI", **{code[c]: nome(c) for c in cand}},
            "voti": rows, "indicatori": ind, "predefinito": "FORTE_N",
            "barre": {"titolo": "Preferenze ai candidati FdI", "den": "TOT", "unita": "preferenze", "max": 12,
                      "voci": [{"k": code[c], "nome": "Matteo Forte" if code[c] == "FORTE" else nome(c),
                                "colore": "#1d4e9e" if code[c] == "FORTE" else "#8fa9d4"} for c in order]}}


catalogo = []
for build in (camera2022, regionali2023_pref_fdi):
    e = build()
    n = save(f"elezioni/{e['id']}.json", e)
    catalogo.append({k: e[k] for k in ("id", "titolo", "data", "descrizione")})
    print(e["id"], round(n / 1e3), "KB", len(e["voti"]), "sezioni")
save("catalogo.json", sorted(catalogo, key=lambda x: x["data"], reverse=True))
