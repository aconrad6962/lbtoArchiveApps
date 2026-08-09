#!/usr/bin/env python3
"""Cross-match an object-name list with SIMBAD and extract K-type class-III giants.

Usage:
  python -m pip install astroquery astropy pandas
  python find_kIII_simbad.py allObjNames2.txt

Outputs:
  simbad_all_matches.csv
  simbad_KIII_giants.csv
  simbad_near_KIII.csv
  simbad_unresolved.txt
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import pandas as pd
from astroquery.simbad import Simbad

BATCH = 100


def norm_sptype(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return re.sub(r"\s+", "", str(value).upper())


def is_exact_k_iii(sp: str) -> bool:
    """K0–K9 with luminosity class III, including decimals and qualifiers."""
    # Examples matched: K0III, K1.5III, K3IIIa, K2IIIb, K0/1III
    # Excludes II, III-IV, IV and supergiants.
    if not sp.startswith("K"):
        return False
    return re.search(r"K(?:[0-9](?:\.[0-9])?|[0-9]/[0-9]).*III(?:A|AB|B)?(?:$|[^I-])", sp) is not None \
        and "III-IV" not in sp and "II/III" not in sp and "II-III" not in sp


def is_near_k_iii(sp: str) -> bool:
    if not sp.startswith("K"):
        return False
    return any(x in sp for x in ("III-IV", "II-III", "II/III", "IV-III", "III/IV"))


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python find_kIII_simbad.py <object_names.txt>", file=sys.stderr)
        return 2

    input_path = Path(sys.argv[1])
    names = [x.strip() for x in input_path.read_text(errors="replace").splitlines() if x.strip()]

    simbad = Simbad()
    simbad.add_votable_fields("sp_type", "otype", "V")

    rows: list[dict[str, object]] = []
    unresolved: list[str] = []

    for start in range(0, len(names), BATCH):
        batch = names[start:start + BATCH]
        try:
            table = simbad.query_objects(batch)
        except Exception as exc:
            print(f"Batch {start // BATCH + 1} failed: {exc}; retrying once", file=sys.stderr)
            time.sleep(5)
            table = simbad.query_objects(batch)

        if table is None:
            unresolved.extend(batch)
            continue

        df = table.to_pandas()
        # astroquery >= 0.4.8 returns USER_SPECIFIED_ID rather than
        # SCRIPT_NUMBER_ID.  This is the submitted object name.
        found_names: set[str] = set()
        for _, r in df.iterrows():
            original = r.get("user_specified_id", r.get("USER_SPECIFIED_ID", ""))
            if isinstance(original, bytes):
                original = original.decode("utf-8", "replace")
            original = str(original).strip()
            if not original:
                # Defensive fallback for older astroquery versions.
                script_id = r.get("script_number_id", r.get("SCRIPT_NUMBER_ID"))
                if script_id is None or pd.isna(script_id):
                    continue
                original = batch[int(script_id) - 1]
            found_names.add(original)
            sp_raw = r.get("sp_type", r.get("SP_TYPE", ""))
            sp = norm_sptype(sp_raw)
            rows.append({
                "input_name": original,
                "main_id": r.get("main_id", r.get("MAIN_ID", "")),
                "spectral_type": sp_raw,
                "object_type": r.get("otype", r.get("OTYPE", "")),
                "V_mag": r.get("V", r.get("FLUX_V", "")),
                "is_KIII": is_exact_k_iii(sp),
                "is_near_KIII": is_near_k_iii(sp),
            })

        for name in batch:
            if name not in found_names:
                unresolved.append(name)

        print(f"Processed {min(start+BATCH, len(names))}/{len(names)}", file=sys.stderr)
        time.sleep(0.3)

    all_df = pd.DataFrame(rows).sort_values(["is_KIII", "input_name"], ascending=[False, True])
    all_df.to_csv("simbad_all_matches.csv", index=False)
    all_df[all_df["is_KIII"]].to_csv("simbad_KIII_giants.csv", index=False)
    all_df[all_df["is_near_KIII"]].to_csv("simbad_near_KIII.csv", index=False)
    Path("simbad_unresolved.txt").write_text("\n".join(unresolved) + ("\n" if unresolved else ""))

    print(f"Resolved: {len(all_df)}")
    print(f"K III giants: {int(all_df['is_KIII'].sum()) if len(all_df) else 0}")
    print(f"Near K III: {int(all_df['is_near_KIII'].sum()) if len(all_df) else 0}")
    print(f"Unresolved: {len(unresolved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
