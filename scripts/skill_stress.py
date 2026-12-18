"""Stress-test the luck-vs-edge result: other lookbacks and horizons, account sizes, and
bull vs bear stretches. Same method as lcr.skill; prints one line per variant.

    python scripts/skill_stress.py --db data/universe.sqlite --out data/research/skill_stress.json
"""
import argparse, json, sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr import skill  # noqa: E402

W = None


def _init(db):
    global W
    W = skill.load(db)


def job(args):
    name, tst, size_band = args
    wallets = W
    res, s = skill.run(wallets, tst)
    return name, res, s


def variants():
    b = skill.Test(random_draws=500)
    return [
        ("base 90d->30d", b),
        ("lookback 60d", replace(b, past_days=60)),
        ("lookback 180d", replace(b, past_days=180)),
        ("horizon 7d", replace(b, fwd_days=7)),
        ("horizon 90d", replace(b, fwd_days=90, step_days=14)),
        ("accounts $100k+", replace(b, min_account=100_000)),
        ("accounts $1M+", replace(b, min_account=1_000_000)),
        ("top 10", replace(b, top_n=10)),
        ("top 50", replace(b, top_n=50)),
        ("stricter: ret 20%, dd 10%", replace(b, min_return=0.20, max_drawdown=0.10)),
        ("looser: ret 5%, dd 25%", replace(b, min_return=0.05, max_drawdown=0.25)),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    out = {}
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.db,)) as ex:
        for name, res, s in ex.map(job, [(n, t, None) for n, t in variants()]):
            f, tr, wr = s["filters_top_sharpe"], s["top_return"], s["bottom_return"]
            # bull vs bear: split cutoffs by the pool's own median next-30d return
            up = res.pool_median > 0
            ex_ = res.filters_top_sharpe_mean - res.careful_mean
            out[name] = {"summary": s, "excess_up_markets": ex_[up].mean(), "excess_down_markets": ex_[~up].mean(),
                         "cutoffs_up": int(up.sum()), "cutoffs_down": int((~up).sum())}
            print(f"{name:28s} vs random {f['avg_excess_vs_random']:+.1%} t {f['t_stat']:+.1f} | vs careful {f['avg_excess_vs_careful']:+.1%} t {f['t_stat_vs_careful']:+.1f} beat {f['share_beating_careful']:.0%}"
                  f" | vs careful in up mkts {out[name]['excess_up_markets']:+.1%} down {out[name]['excess_down_markets']:+.1%}"
                  f" | chase-top {tr['avg_excess_vs_random']:+.1%} t {tr['t_stat']:+.1f} | worst {wr['avg_excess_vs_random']:+.1%} t {wr['t_stat']:+.1f}"
                  f" | cutoffs {s['cutoffs']}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
