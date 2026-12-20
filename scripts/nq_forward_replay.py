"""Local check (not run in CI: needs the daytrade-lab LSE cache, which is never
committed). Replays the forward-log port (lcr.nqfwd) on the last N sessions of
the cached NQ futures and checks every trade and day P&L against the lab's
engine (daytrade-lab/lab/nqimp). Prints only counts and differences, no prices.

    python scripts/nq_forward_replay.py C:/Users/evanm/Downloads/Liquid/daytrade-lab 202612
"""
import glob
import os
import pickle
import sys

import numpy as np
import pandas as pd

from lcr import nqfwd

lab, month = sys.argv[1], sys.argv[2]
sys.path[:0] = [os.path.join(lab, "lab", "nqimp"), os.path.join(lab, "lab", "v2")]
import engine as E      # noqa: E402
import lsegrid          # noqa: E402

# port: only the last ~2.5 months of bars, like the live job (45 days + margin)
files = sorted(glob.glob(os.path.join(lab, "data", "lse_fut", "NASDAQ100.F_*.pkl")))[-3:]
df = pd.concat([pickle.load(open(f, "rb")) for f in files]).drop_duplicates("timestamp")
df.index = pd.to_datetime(df["timestamp"]).dt.tz_localize("UTC")
g = nqfwd.build_grid(df[["open", "high", "low", "close", "volume"]].sort_index())
F = nqfwd.band_feats(g)

gl = lsegrid.load("NQ")
lab_tr = E.gen_trades(gl, {"k": 1, "m": 0.75, "hold": 30})
m0 = int(month) * 100
lab_tr = lab_tr[(lab_tr.day > m0) & (lab_tr.day < m0 + 100)].reset_index(drop=True)
days = gl.days[(gl.days > m0) & (gl.days < m0 + 100)]

port = []
for d in range(len(g.days)):
    if m0 < g.days[d] < m0 + 100:
        for t in nqfwd.day_signals(g, F, d):
            port.append({"day": int(g.days[d]), **t})
port = pd.DataFrame(port)
print("sessions", len(days), "lab trades", len(lab_tr), "port trades", len(port))
key = ["day", "em", "xm", "dir"]
same_keys = len(port) == len(lab_tr) and (port[key].to_numpy() == lab_tr[key].to_numpy()).all()
lab_pts = (lab_tr["dir"] * (lab_tr["xp"] - lab_tr["ep"])).to_numpy()
print("same entries/exits/direction:", same_keys)
if same_keys:
    print("max |points diff|:", float(np.abs(port["pts"].to_numpy() - lab_pts).max()),
          " max |S diff|:", float(np.abs(port["S"].to_numpy() - lab_tr["S"].to_numpy()).max()))
    # day layer at 1 NQ and 5 MNQ vs lab day_arrays
    for small, size in [(False, (1, 20.0, 4.50)), (True, (5, 2.0, 1.24))]:
        gp, wp = E.trade_points(lab_tr, lab_tr["dir"].to_numpy(float)[None, :], np.ones(len(lab_tr)))
        pl, wl = E.day_arrays(lab_tr, days, gp, wp, size, 500, 800)
        pp, wpp = [], []
        for day in days:
            rows = port[port.day == day].to_dict("records")
            p, w, _ = nqfwd.apply_day(rows, small)
            pp.append(p); wpp.append(w)
        print(f"day P&L {'5 MNQ' if small else '1 NQ'}: max |diff| ${np.abs(np.array(pp) - pl[0]).max():.6f}, "
              f"worst max |diff| ${np.abs(np.array(wpp) - wl[0]).max():.6f}")
print("rolls found by the port:", g.rolls)

# ---- second setup: core + prior-day high/low breakout vs lab moredays.combine
import moredays as MD   # noqa: E402
import pdhl as PL       # noqa: E402

LF = nqfwd.level_feats(g)
lab_c = MD.combine([MD.tag(E.gen_trades(gl, MD.CORE), "NQ", "core"), PL.part(gl, "NQ", 1.0)])
lab_c = lab_c[(lab_c.day > m0) & (lab_c.day < m0 + 100)].sort_values(["day", "em"]).reset_index(drop=True)
port_c = []
for d in range(len(g.days)):
    if m0 < g.days[d] < m0 + 100:
        port_c += [{"day": int(g.days[d]), **t} for t in nqfwd.combo_signals(g, F, LF, d)]
port_c = pd.DataFrame(port_c)
print("core+PDHL: lab trades", len(lab_c), "port trades", len(port_c),
      "| pdhl trades lab/port", int((lab_c.src == "pdhl").sum()), int((port_c.src == "pdhl").sum()))
same = len(port_c) == len(lab_c) and (port_c[key].to_numpy() == lab_c[key].to_numpy()).all() \
    and (port_c["src"].to_numpy() == lab_c["src"].to_numpy()).all()
print("core+PDHL same entries/exits/direction/source:", same)
if same:
    lab_pts = (lab_c["dir"] * (lab_c["xp"] - lab_c["ep"])).to_numpy()
    print("max |points diff|:", float(np.abs(port_c["pts"].to_numpy() - lab_pts).max()),
          " max |worst diff|:", float(np.abs(port_c["worst_pts"].to_numpy() - lab_c["w"].to_numpy()).max()))
    for small, size in [(False, (1, 20.0, 4.50)), (True, (5, 2.0, 1.24))]:
        gp, wp = E.trade_points(lab_c, lab_c["dir"].to_numpy(float)[None, :], np.ones(len(lab_c)))
        pl, wl = E.day_arrays(lab_c, days, gp, wp, size, 500, 800)
        pp, wpp = [], []
        for day in days:
            p, w, _ = nqfwd.apply_day(port_c[port_c.day == day].to_dict("records"), small)
            pp.append(p); wpp.append(w)
        print(f"core+PDHL day P&L {'5 MNQ' if small else '1 NQ'}: max |diff| ${np.abs(np.array(pp) - pl[0]).max():.6f}, "
              f"worst max |diff| ${np.abs(np.array(wpp) - wl[0]).max():.6f}")
