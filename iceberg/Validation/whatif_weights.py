"""What-if test for Iceberg's uncalibrated numbers (2026-12-28).

Question it answers: if one of the model's guessed numbers were different, would
the ranking of trouble spots change? It does NOT find the right value for any
number. Only real call data can do that.

    python Validation/whatif_weights.py            (from inside iceberg/)
    python Validation/whatif_weights.py --populations 10

How it works:
1. Copies Latent/LatentPayload.py and Aggregation/PathCongestion.py into a
   temporary folder, once unchanged and once per nudge, with exactly one number
   changed in each copy. Nothing in the repository is written to.
2. Runs whatif_runner.py on each copy. The runner sends the same made-up callers
   through the real IntegrationLoop every time.
3. Compares each nudged run with the unchanged run, population by population.

If a number's line in the model is reworded, the matching pattern below stops
matching and this script fails loudly instead of testing the wrong thing.

Columns printed:
- agree: Kendall rank agreement between the nudged and unchanged ranking of
  stops (1.000 means the same order). Mean and worst over the runs.
- top1 / top3 changed: runs where the top stop, or the set of top three stops,
  is different.
- max score shift: largest change in any stop's score (scores run 0 to 1).
- max peak shift: largest change in callers' mean worst-moment frustration.
- outcomes same: whether every run kept the same count of call outcomes.
"""
import argparse
import itertools
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ICE = pathlib.Path(__file__).resolve().parent.parent
RUNNER = pathlib.Path(__file__).resolve().parent / "whatif_runner.py"
LP, PC = "LatentPayload.py", "PathCongestion.py"

# (plain name with the current value, file, pattern as (prefix)(number), kind)
# kind: "f" a decimal, "n" a whole number nudged by percent, "i" a small whole
# number nudged by one or two.
NUMBERS = [
    ("distress weight: frustration (0.30)", PC, r"^(W_FRUSTRATION\s*=\s*)([0-9.]+)", "f"),
    ("distress weight: trust lost (0.25)", PC, r"^(W_TRUST_DECAY\s*=\s*)([0-9.]+)", "f"),
    ("distress weight: stumble count (0.25)", PC, r"^(W_FRICTION\s*=\s*)([0-9.]+)", "f"),
    ("distress weight: volatility (0.10)", PC, r"^(W_VOLATILITY\s*=\s*)([0-9.]+)", "f"),
    ("distress weight: memory (0.10)", PC, r"^(W_MEMORY\s*=\s*)([0-9.]+)", "f"),
    ("stumble count scale (20)", PC, r"^(FRICTION_NORM\s*=\s*)([0-9.]+)", "f"),
    ("worst-caller weight (0.6)", PC, r"^(PEAK_WEIGHT\s*=\s*)([0-9.]+)", "f"),
    ("free stumbles before escalation (1)", LP, r"^(\s+_TOLERANCE: int = )(\d+)", "i"),
    ("stumble count cap (20)", LP, r"^(\s+_FRICTION_CAP: int = )(\d+)", "n"),
    ("felt-wait stretch (0.5)", LP, r"^(\s+_DILATION_K: float = )([0-9.]+)", "f"),
    ("relief rate (0.1)", LP, r"^(\s+_RELIEF_RATE: float = )([0-9.]+)", "f"),
    ("trust overshoot cap (0.1)", LP, r"^(\s+_TRUST_OVERSHOOT_CAP: float = )([0-9.]+)", "f"),
    ("stumbles forgiven per relief (1)", LP, r"^(\s+_FRICTION_DECAY_PER_RELIEF: int = )(\d+)", "i"),
    ("wait scale in seconds (300)", LP, r"^(\s+_WAIT_NORMALIZATION_SECONDS: float = )([0-9.]+)", "f"),
    ("trust loss per stumble (0.01)", LP,
     r"(self\.trust_scalar - )(0\.01)(?= \* caller_dynamic\.frustration)", "f"),
    ("volatility gain per stumble (0.005)", LP,
     r"(self\.volatility \+ )(0\.005)(?= \* \(1\.0 \+ over_tol\))", "f"),
    ("memory gain per stumble (0.01)", LP,
     r"(self\.memory_flag \+ )(0\.01)(?= \* \(1\.0 \+ over_tol\))", "f"),
    ("starting patience (0.5)", LP, r"^(    patience: float = )([0-9.]+)", "f"),
    ("starting escalation rate (0.05)", LP, r"^(    escalation_rate: float = )([0-9.]+)", "f"),
]


def nudges(kind, value):
    if kind == "i":
        out = [("-1", value - 1), ("+1", value + 1), ("+2", value + 2)]
        return [n for n in out if n[1] >= 0]
    out = [("-50%", value * 0.5), ("-25%", value * 0.75), ("+25%", value * 1.25), ("+50%", value * 1.5)]
    if kind == "n":
        return [(label, int(round(v))) for label, v in out]
    return out


def make_variants(work):
    source = {LP: (ICE / "Latent" / LP).read_text(encoding="utf-8"),
              PC: (ICE / "Aggregation" / PC).read_text(encoding="utf-8")}
    base = work / "base"
    base.mkdir()
    for name, text in source.items():
        (base / name).write_text(text, encoding="utf-8")
    jobs = [(base, None)]
    for index, (plain, file, pattern, kind) in enumerate(NUMBERS):
        found = re.findall(pattern, source[file], flags=re.M)
        if len(found) != 1:
            raise SystemExit(f"'{plain}': expected its line once in {file}, found {len(found)}. "
                             "The model changed; update the pattern before trusting this test.")
        value = int(found[0][1]) if kind == "i" else float(found[0][1])
        for step, (label, new_value) in enumerate(nudges(kind, value)):
            folder = work / f"n{index:02d}_{step}"
            folder.mkdir()
            for name, text in source.items():
                if name == file:
                    text, count = re.subn(pattern, lambda m: m.group(1) + repr(new_value), text, flags=re.M)
                    assert count == 1
                (folder / name).write_text(text, encoding="utf-8")
            jobs.append((folder, (plain, label)))
    return jobs


def run_one(job, populations):
    folder, what = job
    done = subprocess.run([sys.executable, "-B", str(RUNNER), str(folder), str(populations)],
                          capture_output=True, text=True, cwd=str(folder))
    if done.returncode != 0:
        tail = (done.stderr.strip().splitlines() or ["no error text"])[-1]
        raise SystemExit(f"run failed for {what}: {tail}")
    return what, json.loads(done.stdout)


def ranking(loads):
    return [name for name, _ in sorted(loads.items(), key=lambda item: (-item[1], item[0]))]


def agreement(a, b):
    pos_a = {n: i for i, n in enumerate(a)}
    pos_b = {n: i for i, n in enumerate(b)}
    same = different = 0
    for x, y in itertools.combinations(a, 2):
        sign = (pos_a[x] - pos_a[y]) * (pos_b[x] - pos_b[y])
        same += sign > 0
        different += sign < 0
    return (same - different) / (same + different)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--populations", type=int, default=10, help="made-up caller populations per run")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="iceberg_whatif_") as tmp:
        jobs = make_variants(pathlib.Path(tmp))
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda j: run_one(j, args.populations), jobs))
    base = next(out for what, out in results if what is None)
    per_number = {}
    for what, out in results:
        if what is None:
            continue
        for b, v in zip(base, out):
            rank_b, rank_v = ranking(b["loads"]), ranking(v["loads"])
            per_number.setdefault(what[0], []).append({
                "agree": agreement(rank_b, rank_v),
                "top1": rank_b[0] != rank_v[0],
                "top3": set(rank_b[:3]) != set(rank_v[:3]),
                "score": max(abs(v["loads"][n] - b["loads"][n]) for n in b["loads"]),
                "peak": abs(v["mean_peak"] - b["mean_peak"]),
                "same": v["outcomes"] == b["outcomes"],
            })
    rows = []
    for plain, runs in per_number.items():
        n = len(runs)
        rows.append((sum(r["agree"] for r in runs) / n, min(r["agree"] for r in runs), plain, n,
                     sum(r["top1"] for r in runs), sum(r["top3"] for r in runs),
                     max(r["score"] for r in runs), max(r["peak"] for r in runs),
                     all(r["same"] for r in runs)))
    rows.sort()
    print(f"{'number (current value)':40s} runs  agree(mean) agree(worst) top1 changed top3 changed "
          "max score shift max peak shift outcomes same")
    for mean, worst, plain, n, top1, top3, score, peak, same in rows:
        print(f"{plain:40s} {n:4d}  {mean:11.3f} {worst:12.3f} {top1:8d}/{n:<3d} {top3:8d}/{n:<3d} "
              f"{score:15.4f} {peak:14.4f} {same}")
    total = sum(r[3] for r in rows)
    print(f"totals: {total} nudged runs; top stop changed in {sum(r[4] for r in rows)}; "
          f"top-three set changed in {sum(r[5] for r in rows)}")
    print(f"unchanged model: {len(base[0]['loads'])} stops ranked, {base[0]['callers']} callers per population, "
          f"outcomes {base[0]['outcomes']}")
    print("unchanged model, top stop per population:", [ranking(b["loads"])[0] for b in base])


if __name__ == "__main__":
    main()
