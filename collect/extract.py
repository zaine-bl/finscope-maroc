"""
FinScope Maroc — Ingestion (collect)
=====================================
Lit un fichier IPC du HCP (XLSX, format large), le dépivote au grain canonique
(ville × catégorie × mois|année) et écrit un CSV propre + un enregistrement de
provenance (SHA-256).

Le MÊME code sert au mensuel (I_I4166) et à l'annuel (I_I3981) : la seule
différence est dans la config SOURCES (fréquence + parseur de période).

Usage :
    python extract.py I_I4166
    python extract.py I_I3981
"""
from __future__ import annotations
import hashlib, re, sys, json, datetime as dt
from pathlib import Path
import pandas as pd

# --- Chemins (le script est dans collect/, la racine est un niveau au-dessus) ---
ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# --- Config des sources (même structure, 2 fréquences) ---
SOURCES = {
    "I_I4166": {"file": "i_i4166_data.xlsx", "frequency": "MONTHLY"},
    "I_I3981": {"file": "i_i3981_data.xlsx", "frequency": "ANNUAL"},
}

# Mois FR abrégés -> numéro (tels qu'observés dans les en-têtes du fichier)
MONTH_MAP = {
    "Janv": 1, "Févr": 2, "Mars": 3, "Avr": 4, "Mai": 5, "Juin": 6,
    "Juill": 7, "Août": 8, "Sept": 9, "Oct": 10, "Nov": 11, "Déc": 12,
}

# Niveau de la hiérarchie selon la longueur du code
LEVEL_BY_LEN = {2: "division", 3: "groupe", 4: "classe"}

CANONICAL_COLS = [
    "reference_date", "geography_code", "category_code", "category_label",
    "category_level", "parent_code", "cpi_value", "frequency",
    "index_base_year", "source_id",
]
NATURAL_KEY = ["reference_date", "geography_code", "category_code",
               "frequency", "index_base_year"]


# ----------------------------------------------------------------- utilitaires
def sha256(path: Path) -> str:
    """Empreinte du fichier brut (détection de changement + provenance)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


# -------------------------------------------------------------------- parsing
def parse_period(token, frequency: str) -> dt.date:
    """
    Convertit un en-tête de colonne en date (1er du mois / de l'année).
      MONTHLY : 'Août-2026' -> date(2026, 8, 1)
      ANNUAL  : '2025' ou 2025 -> date(2025, 1, 1)
    """
    if frequency == "ANNUAL":
        year = int(float(token))              # gère '2025', 2025 ou 2025.0
        return dt.date(year, 1, 1)
    # MONTHLY : '<Mois>-AAAA'
    mon_str, year_str = str(token).split("-")
    month = MONTH_MAP[mon_str.strip()]        # lève KeyError si mois inconnu
    return dt.date(int(year_str), month, 1)


def split_category(raw: str) -> dict:
    """
    '(0111) PAIN ET CEREALES'
        -> {'code': '0111', 'label': 'PAIN ET CEREALES',
            'level': 'classe', 'parent_code': '011'}

    Niveau selon la longueur du code : GR=GENERAL, 2=division, 3=groupe, 4=classe.
    parent_code : le code tronqué d'un niveau (0111->011->01->GR) ; None pour GR.
    """
    m = re.match(r"^\((\w+)\)\s*(.*)$", str(raw).strip())
    if not m:
        raise ValueError(f"catégorie non reconnue : {raw!r}")
    code, label = m.group(1), m.group(2).strip()

    if code == "GR":
        level, parent = "GENERAL", None
    else:
        level = LEVEL_BY_LEN[len(code)]       # 2/3/4 -> division/groupe/classe
        parent = "GR" if len(code) == 2 else code[:-1]   # 01->GR, 011->01, 0111->011

    return {"code": code, "label": label, "level": level, "parent_code": parent}


def geography_type(name: str) -> str:
    """'National' -> 'NATIONAL' ; toute autre ville -> 'CITY'."""
    return "NATIONAL" if str(name).strip().lower() == "national" else "CITY"


# ------------------------------------------------------------------- pipeline
def read_data(path: Path) -> pd.DataFrame:
    """Lit l'onglet 'Data'. La vraie ligne d'en-tête est la 2e (ligne de titre au-dessus)."""
    df = pd.read_excel(path, sheet_name="Data", header=1)
    df = df.rename(columns={df.columns[0]: "geography", df.columns[1]: "category"})
    return df


def unpivot(df: pd.DataFrame) -> pd.DataFrame:

    
    """
    Passe du format LARGE au format LONG.
      id_vars  : 'geography', 'category'
      colonnes de valeur : toutes les périodes (mois ou années)
      Résultat : geography | category | period | cpi_value
    """
    df = df.dropna(subset=["geography", "category"])          # enlève lignes vides
    long = df.melt(id_vars=["geography", "category"],
                   var_name="period", value_name="cpi_value")
    long = long.dropna(subset=["cpi_value"])                  # garde l'existant
    return long


def standardize(long_df: pd.DataFrame, source_id: str, frequency: str) -> pd.DataFrame:
    """Construit les colonnes canoniques à partir du format long brut."""
    cat = long_df["category"].apply(split_category).apply(pd.Series)
    out = pd.DataFrame({
        "reference_date": long_df["period"].apply(lambda p: parse_period(p, frequency)),
        "geography_code": long_df["geography"].astype(str).str.strip(),
        "category_code": cat["code"],
        "category_label": cat["label"],
        "category_level": cat["level"],
        "parent_code": cat["parent_code"],
        "cpi_value": long_df["cpi_value"].astype(float),
        "frequency": frequency,
        "index_base_year": 2017,
        "source_id": source_id,
    })
    return out[CANONICAL_COLS]


def validate(df: pd.DataFrame) -> None:
    """Garde-fous : lève une erreur si une règle est violée (sinon on charge du vide)."""
    assert len(df) > 0, "aucune ligne extraite"
    assert df["cpi_value"].notna().all(), "valeurs cpi manquantes"
    assert (df["cpi_value"] > 0).all(), "valeurs cpi non positives"
    dups = df.duplicated(subset=NATURAL_KEY).sum()
    assert dups == 0, f"{dups} doublons sur la clé naturelle"
    n_geo = df["geography_code"].nunique()
    n_cat = df["category_code"].nunique()
    print(f"  validation OK — {len(df):,} lignes | {n_geo} géographies | {n_cat} catégories")


# ----------------------------------------------------------------------- main
def run(source_id: str) -> None:
    cfg = SOURCES[source_id]
    raw_path = RAW_DIR / cfg["file"]
    print(f"[{source_id}] lecture {raw_path.name}")
    checksum = sha256(raw_path)

    df = read_data(raw_path)
    long_df = unpivot(df)
    std = standardize(long_df, source_id, cfg["frequency"])
    validate(std)

    out_csv = OUT_DIR / f"{source_id.lower()}_observations.csv"
    std.to_csv(out_csv, index=False, encoding="utf-8")

    registry = {
        "source_id": source_id,
        "source_file": cfg["file"],
        "sha256": checksum,
        "rows": int(len(std)),
        "ingested_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    (OUT_DIR / f"{source_id.lower()}_registry.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=2))
    print(f"  écrit {out_csv.name} + registry (sha256={checksum[:12]}…)")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "I_I4166"
    if src not in SOURCES:
        sys.exit(f"source inconnue : {src} (attendu : {list(SOURCES)})")
    run(src)
