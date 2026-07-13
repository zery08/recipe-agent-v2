"""Etch 공정 recipe / incoming / SPAS 계측 mock 데이터를 SQLite로 생성한다.

사용법:
    uv run python scripts/generate_db.py [--db <path>] [--runs 100] [--seed 42]

스키마:
    recipes       - recipe 마스터
    recipe_steps  - recipe별 step (개수/이름이 가변적)
    step_params   - step별 파라미터 (~50개, EAV 구조)
    runs          - 실험 1건 = 1 run. incoming 정보 ~20 컬럼
    spas          - 계측 데이터: run × zone × word_line × item
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------- 도메인 정의

# step 기본 시퀀스. 실제 recipe는 이 중 일부가 빠지거나 변형된 이름을 쓴다.
STEP_VARIANTS: list[tuple[str, list[str]]] = [
    ("STAB", ["STAB", "STABILIZE", "STB"]),
    ("BREAKTHROUGH", ["BT", "BREAKTHROUGH", "B/T"]),
    ("MAIN_ETCH_1", ["ME1", "MAIN_ETCH", "MAIN ETCH 1", "M/E1"]),
    ("MAIN_ETCH_2", ["ME2", "MAIN_ETCH_2", "MAIN ETCH 2"]),
    ("SOFT_LANDING", ["SL", "SOFT_LANDING", "SOFT LANDING"]),
    ("OVER_ETCH", ["OE", "OVER_ETCH", "O/E"]),
    ("FLASH", ["FLASH", "FLS"]),
    ("ASH", ["ASH", "ASHING", "PR_STRIP"]),
    ("PASSIVATION", ["PASS", "PASSIVATION", "PSV"]),
    ("DECHUCK", ["DECHUCK", "DCHK", "DE-CHUCK"]),
]

# step별 파라미터 ~50개: (이름, 단위, 최소, 최대)
PARAM_DEFS: list[tuple[str, str, float, float]] = [
    # gas flows (sccm)
    *[(f"GAS_{g}", "sccm", lo, hi) for g, lo, hi in [
        ("CF4", 0, 200), ("CHF3", 0, 150), ("CH2F2", 0, 100), ("C4F6", 0, 80),
        ("C4F8", 0, 80), ("O2", 0, 100), ("AR", 0, 800), ("N2", 0, 200),
        ("HE", 0, 400), ("SF6", 0, 120), ("NF3", 0, 100), ("HBR", 0, 300),
        ("CL2", 0, 200), ("COS", 0, 50), ("CH4", 0, 60),
    ]],
    # power / RF
    ("SOURCE_POWER", "W", 500, 3000),
    ("BIAS_POWER", "W", 100, 2000),
    ("SOURCE_FREQ", "MHz", 13.56, 60),
    ("BIAS_FREQ", "MHz", 0.4, 13.56),
    ("PULSE_FREQ", "Hz", 0, 5000),
    ("PULSE_DUTY", "%", 10, 100),
    ("RF_MATCH_C1", "pos", 0, 100),
    ("RF_MATCH_C2", "pos", 0, 100),
    ("VDC", "V", -2000, -100),
    ("VPP", "V", 200, 4000),
    # pressure / time
    ("PRESSURE", "mT", 5, 200),
    ("APC_ANGLE", "deg", 10, 90),
    ("STEP_TIME", "sec", 5, 300),
    ("RAMP_TIME", "sec", 0, 10),
    ("EPD_DELAY", "sec", 0, 30),
    ("OVERETCH_PCT", "%", 0, 50),
    # temperature
    ("ESC_TEMP_C", "degC", -20, 80),
    ("ESC_TEMP_E1", "degC", -20, 80),
    ("ESC_TEMP_E2", "degC", -20, 80),
    ("ESC_TEMP_E3", "degC", -20, 80),
    ("WALL_TEMP", "degC", 40, 90),
    ("TOP_TEMP", "degC", 40, 120),
    ("HE_PRESS_CENTER", "Torr", 5, 40),
    ("HE_PRESS_EDGE", "Torr", 5, 40),
    ("ESC_VOLTAGE", "V", 200, 3000),
    # misc / tuning knobs
    ("TCP_TAP", "pos", 0, 10),
    ("EDGE_RING_HEIGHT", "mm", 0, 5),
    ("GAS_RATIO_CENTER", "%", 0, 100),
    ("GAS_RATIO_EDGE", "%", 0, 100),
    ("PHASE_ANGLE", "deg", 0, 180),
    ("MAGNET_CURRENT", "A", 0, 30),
    ("STAB_TIME", "sec", 1, 30),
    ("BASE_PRESSURE", "mT", 0.1, 2),
    ("LEAK_RATE_SPEC", "mT/min", 0.1, 1),
    ("CHILLER_FLOW", "lpm", 1, 20),
    ("PUMP_SPEED", "%", 50, 100),
    ("BIAS_RAMP_RATE", "W/s", 0, 500),
    ("SRC_RAMP_RATE", "W/s", 0, 500),
]
assert len(PARAM_DEFS) >= 50, len(PARAM_DEFS)

ZONES = ["C", "T1", "T2", "T3", "T4"]
WORD_LINES = [f"WL{n}" for n in
              [5, 12, 25, 38, 50, 63, 75, 88, 100, 113, 123, 138, 150, 163,
               175, 188, 200, 213, 225, 238]]
SPAS_ITEMS: list[tuple[str, float, float]] = [  # (item, base, spread)
    ("MIN_CD_IH", 42.0, 3.0), ("MIN_HTH", 55.0, 4.0), ("MAX_CD", 68.0, 3.5),
    ("TOP_CD", 75.0, 3.0), ("MID_CD", 60.0, 3.0), ("BTM_CD", 48.0, 3.5),
    ("BOW_CD", 72.0, 4.0), ("NECK_CD", 45.0, 3.0), ("DEPTH", 5200.0, 150.0),
    ("TAPER_ANG", 88.5, 0.8), ("ELLIPTICITY", 1.02, 0.04),
    ("CD_UNIFORMITY", 2.5, 1.0), ("OVERLAY_X", 0.0, 1.5), ("OVERLAY_Y", 0.0, 1.5),
    ("SELECTIVITY", 12.0, 2.0), ("MASK_REMAIN", 850.0, 80.0),
    ("STRIATION", 1.5, 0.5), ("DISTORTION", 0.8, 0.3),
    ("TILT_X", 0.0, 0.5), ("TILT_Y", 0.0, 0.5),
]

EQP_IDS = ["ETCH01", "ETCH02", "ETCH03", "ETCH04"]
CHAMBERS = ["CHA", "CHB", "CHC", "CHD"]
PPIDS = [f"PP_HARC_{i:02d}" for i in range(1, 7)]
MOLD_RECIPES = [f"MOLD_RCP_{i:03d}" for i in range(1, 9)]
MASK_TYPES = ["ACL", "SOH", "SiON"]
PRODUCTS = ["V9_TLC", "V9_QLC", "V10_TLC"]

SCHEMA = """
CREATE TABLE recipes (
    recipe_id   TEXT PRIMARY KEY,
    recipe_name TEXT NOT NULL,
    process     TEXT NOT NULL,
    version     INTEGER NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE recipe_steps (
    step_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id  TEXT NOT NULL REFERENCES recipes(recipe_id),
    step_order INTEGER NOT NULL,
    step_name  TEXT NOT NULL,      -- 실제 표기 (recipe마다 조금씩 다름)
    step_group TEXT NOT NULL       -- 정규화된 step 이름 (검색용)
);
CREATE TABLE step_params (
    step_id     INTEGER NOT NULL REFERENCES recipe_steps(step_id),
    param_name  TEXT NOT NULL,
    param_value REAL NOT NULL,
    unit        TEXT NOT NULL,
    PRIMARY KEY (step_id, param_name)
);
CREATE TABLE runs (
    run_id              TEXT PRIMARY KEY,
    recipe_id           TEXT NOT NULL REFERENCES recipes(recipe_id),
    ppid                TEXT NOT NULL,
    eqp_id              TEXT NOT NULL,
    chamber_id          TEXT NOT NULL,
    prev_mold_recipe_id TEXT NOT NULL,
    prev_mold_ppid      TEXT NOT NULL,
    lot_id              TEXT NOT NULL,
    wafer_id            TEXT NOT NULL,
    slot_no             INTEGER NOT NULL,
    run_date            TEXT NOT NULL,
    product_code        TEXT NOT NULL,
    layer               TEXT NOT NULL,
    route_id            TEXT NOT NULL,
    mask_type           TEXT NOT NULL,
    film_thickness_in   REAL NOT NULL,   -- incoming film 두께 (A)
    incoming_cd_mean    REAL NOT NULL,   -- incoming CD 평균 (nm)
    incoming_cd_sigma   REAL NOT NULL,
    chamber_cum_wafer   INTEGER NOT NULL,-- PM 이후 누적 wafer
    days_since_pm       INTEGER NOT NULL,
    esc_temp_offset     REAL NOT NULL
);
CREATE TABLE spas (
    run_id    TEXT NOT NULL REFERENCES runs(run_id),
    zone      TEXT NOT NULL,
    word_line TEXT NOT NULL,
    item      TEXT NOT NULL,
    value     REAL NOT NULL,
    PRIMARY KEY (run_id, zone, word_line, item)
);
CREATE INDEX idx_spas_item ON spas(item, zone);
CREATE INDEX idx_steps_recipe ON recipe_steps(recipe_id);
"""


def make_recipes(rng: random.Random, n_recipes: int, conn: sqlite3.Connection) -> list[str]:
    recipe_ids = []
    base_date = datetime(2026, 1, 5)
    for i in range(n_recipes):
        rid = f"HARC_RCP_{i + 1:03d}"
        recipe_ids.append(rid)
        conn.execute(
            "INSERT INTO recipes VALUES (?,?,?,?,?)",
            (rid, f"HARC OXIDE ETCH REV{i + 1}", "HARC_ETCH", rng.randint(1, 9),
             (base_date + timedelta(days=rng.randint(0, 150))).strftime("%Y-%m-%d")),
        )
        # step 구성: 8~10개, 일부 recipe는 ME2/FLASH/PASS가 빠짐
        steps = [s for s in STEP_VARIANTS
                 if s[0] in ("STAB", "BREAKTHROUGH", "MAIN_ETCH_1", "OVER_ETCH",
                             "ASH", "DECHUCK")
                 or rng.random() < 0.7]
        for order, (group, variants) in enumerate(steps, start=1):
            cur = conn.execute(
                "INSERT INTO recipe_steps (recipe_id, step_order, step_name, step_group)"
                " VALUES (?,?,?,?)",
                (rid, order, rng.choice(variants), group),
            )
            step_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO step_params VALUES (?,?,?,?)",
                [(step_id, name, round(rng.uniform(lo, hi), 2), unit)
                 for name, unit, lo, hi in PARAM_DEFS],
            )
    return recipe_ids


def recipe_signals(conn: sqlite3.Connection, recipe_id: str) -> dict[str, float]:
    """SPAS 값 생성에 쓸 main etch step의 핵심 knob를 뽑는다 (파라미터-계측 상관관계용)."""
    row = conn.execute(
        """SELECT
             MAX(CASE WHEN p.param_name='SOURCE_POWER' THEN p.param_value END),
             MAX(CASE WHEN p.param_name='BIAS_POWER'   THEN p.param_value END),
             MAX(CASE WHEN p.param_name='GAS_O2'       THEN p.param_value END),
             MAX(CASE WHEN p.param_name='STEP_TIME'    THEN p.param_value END),
             MAX(CASE WHEN p.param_name='PRESSURE'     THEN p.param_value END)
           FROM recipe_steps s JOIN step_params p ON p.step_id = s.step_id
           WHERE s.recipe_id = ? AND s.step_group = 'MAIN_ETCH_1'""",
        (recipe_id,),
    ).fetchone()
    src, bias, o2, t, press = (v or 0.0 for v in row)
    return {
        "cd_shift": (bias - 1000) / 400 + (o2 - 50) / 40,      # nm 단위 영향
        "depth_shift": (src - 1750) / 15 + (t - 150) * 2.5,    # A 단위 영향
        "unif_shift": abs(press - 80) / 60,                    # 균일도 악화
    }


def make_runs(rng: random.Random, n_runs: int, recipe_ids: list[str],
              conn: sqlite3.Connection) -> None:
    base_date = datetime(2026, 2, 1)
    for i in range(n_runs):
        run_id = f"RUN_{i + 1:04d}"
        rid = rng.choice(recipe_ids)
        eqp = rng.choice(EQP_IDS)
        conn.execute(
            "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, rid, rng.choice(PPIDS), eqp, rng.choice(CHAMBERS),
             rng.choice(MOLD_RECIPES), f"PP_MOLD_{rng.randint(1, 4):02d}",
             f"LOT{rng.randint(24000, 26000)}", f"W{rng.randint(1, 25):02d}",
             rng.randint(1, 25),
             (base_date + timedelta(hours=rng.randint(0, 24 * 120))).strftime("%Y-%m-%d %H:%M"),
             rng.choice(PRODUCTS), "CH_HOLE", f"RT{rng.randint(100, 130)}",
             rng.choice(MASK_TYPES),
             round(rng.gauss(52000, 800), 1), round(rng.gauss(78, 2.5), 2),
             round(abs(rng.gauss(1.5, 0.5)), 2), rng.randint(0, 8000),
             rng.randint(0, 45), round(rng.gauss(0, 1.2), 2)),
        )
        sig = recipe_signals(conn, rid)
        chamber_drift = rng.gauss(0, 0.6)  # run 고유 chamber 상태 편차
        rows = []
        for zi, zone in enumerate(ZONES):
            zone_off = (zi - 2) * 0.4 * (1 + sig["unif_shift"])
            for wi, wl in enumerate(WORD_LINES):
                wl_grad = (wi - 10) * 0.08  # 깊이 방향 gradient
                for item, base, spread in SPAS_ITEMS:
                    v = base + rng.gauss(0, spread * 0.25) + chamber_drift * spread * 0.1
                    if "CD" in item or item in ("MIN_HTH", "NECK_CD"):
                        v += sig["cd_shift"] + zone_off + wl_grad
                    elif item == "DEPTH":
                        v += sig["depth_shift"] + zone_off * 20 + wl_grad * 10
                    elif item == "CD_UNIFORMITY":
                        v += sig["unif_shift"] * 2 + abs(zone_off)
                    rows.append((run_id, zone, wl, item, round(v, 3)))
        conn.executemany("INSERT INTO spas VALUES (?,?,?,?,?)", rows)


def generate(db_file: Path, runs: int = 100, recipes: int = 25, seed: int = 42) -> None:
    db_file = Path(db_file)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    db_file.unlink(missing_ok=True)

    rng = random.Random(seed)
    conn = sqlite3.connect(db_file)
    conn.executescript(SCHEMA)
    recipe_ids = make_recipes(rng, recipes, conn)
    make_runs(rng, runs, recipe_ids, conn)
    conn.commit()

    for table in ("recipes", "recipe_steps", "step_params", "runs", "spas"):
        n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table:>14}: {n:,} rows")
    conn.close()
    print(f"\nDB 생성 완료: {db_file}")


def main() -> None:
    from .paths import db_path

    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(db_path()))
    ap.add_argument("--runs", type=int, default=100)
    ap.add_argument("--recipes", type=int, default=25)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    generate(Path(args.db), runs=args.runs, recipes=args.recipes, seed=args.seed)


if __name__ == "__main__":
    main()
