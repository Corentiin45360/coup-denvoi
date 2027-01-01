#!/usr/bin/env python3
"""Statsco tennis : produit tennis.json (ATP + WTA).

Sources (gratuites, sans clé) :
 - Résultats détaillés : Jeff Sackmann (tennis_atp / tennis_wta), via une copie d'archive car ses dépôts ont été retirés,
   licence CC BY-NC-SA 4.0 : usage non commercial, avec mention de la source.
 - Programme du jour : API publique d'ESPN (non officielle).
 - Météo : Open-Meteo (sans clé).
"""
import bisect, csv, io, json, math, re, sys, unicodedata, urllib.request
import datetime as dt
from collections import defaultdict

MAINT = dt.datetime.now(dt.timezone.utc)
ANNEE = MAINT.year
UA = {"User-Agent": "Mozilla/5.0 (Statsco robot)"}
diag, erreurs = [], []


BROW = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/json,text/plain,*/*", "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.espn.com/", "Origin": "https://www.espn.com"}


def get(url, t=60, h=None):
    req = urllib.request.Request(url, headers=h or UA)
    with urllib.request.urlopen(req, timeout=t) as r:
        return r.read().decode("utf-8", "replace")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def tkn(n):
    return "".join(sorted(norm(t) for t in re.split(r"[\s\-]+", n or "") if t))


def fl(x):
    try:
        return float(x)
    except Exception:
        return None


def pc(a, b):
    return round(100.0 * a / b, 1) if b else None


ORD = {"R128": 1, "R64": 2, "R32": 3, "R16": 4, "QF": 5, "SF": 6, "F": 7, "RR": 3, "BR": 6, "ER": 0, "Q1": -3, "Q2": -2, "Q3": -1}
SURF = {"Hard": "hard", "Clay": "clay", "Grass": "grass", "Carpet": "carpet"}

# Villes des tournois (pour la météo) : clé = nom Sackmann normalisé
COORD = {
    "australianopen": (-37.82, 144.98), "brisbane": (-27.47, 153.03), "adelaide": (-34.93, 138.6),
    "auckland": (-36.85, 174.76), "hongkong": (22.32, 114.17), "unitedcup": (-31.95, 115.86),
    "rolandgarros": (48.85, 2.25), "wimbledon": (51.43, -0.21), "usopen": (40.75, -73.85),
    "indianwells": (33.72, -116.31), "miami": (25.96, -80.24), "montecarlo": (43.74, 7.42),
    "madrid": (40.42, -3.7), "rome": (41.93, 12.45), "cincinnati": (39.35, -84.27),
    "toronto": (43.65, -79.38), "montreal": (45.5, -73.57), "shanghai": (31.23, 121.47),
    "paris": (48.85, 2.37), "dubai": (25.2, 55.27), "doha": (25.29, 51.53), "rotterdam": (51.92, 4.48),
    "acapulco": (16.85, -99.9), "barcelona": (41.39, 2.17), "halle": (52.06, 8.36), "queens": (51.49, -0.21),
    "stuttgart": (48.78, 9.18), "hamburg": (53.55, 10.0), "basel": (47.56, 7.59), "vienna": (48.2, 16.37),
    "beijing": (39.9, 116.4), "tokyo": (35.68, 139.69), "stockholm": (59.33, 18.07), "marseille": (43.3, 5.37),
    "montpellier": (43.61, 3.88), "dallas": (32.78, -96.8), "delraybeach": (26.46, -80.07),
    "buenosaires": (-34.6, -58.38), "rio": (-22.9, -43.2), "santiago": (-33.45, -70.67),
    "munich": (48.14, 11.58), "geneva": (46.2, 6.14), "lyon": (45.76, 4.84), "estoril": (38.7, -9.4),
    "eastbourne": (50.77, 0.28), "mallorca": (39.57, 2.65), "newport": (41.49, -71.31),
    "washington": (38.9, -77.04), "atlanta": (33.75, -84.39), "winstonsalem": (36.1, -80.24),
    "chengdu": (30.66, 104.07), "zhuhai": (22.27, 113.58), "seoul": (37.57, 126.98),
    "antwerp": (51.22, 4.4), "metz": (49.12, 6.18), "sofia": (42.7, 23.32), "astana": (51.17, 71.43),
    "cordoba": (-31.42, -64.18), "houston": (29.76, -95.37), "marrakech": (31.63, -8.0),
    "bastad": (56.43, 12.85), "gstaad": (46.47, 7.28), "kitzbuhel": (47.45, 12.39), "umag": (45.43, 13.52),
    "hertogenbosch": (51.69, 5.3), "nottingham": (52.95, -1.15), "berlin": (52.52, 13.4),
    "linz": (48.3, 14.29), "strasbourg": (48.58, 7.75), "rabat": (34.02, -6.83), "bogota": (4.71, -74.07),
    "charleston": (32.78, -79.93), "parma": (44.8, 10.33), "lausanne": (46.52, 6.63),
    "canberra": (-35.28, 149.13), "sydney": (-33.87, 151.2), "melbourne": (-37.81, 144.96),
    "pune": (18.52, 73.86), "tel-aviv": (32.08, 34.78), "telaviv": (32.08, 34.78), "cleveland": (41.5, -81.7),
}

PAYS_EMOJI = {}


# ------------------------------------------------------------------ Sackmann
ARCH = "Aneeshers/tennis-sackmann-archive"  # copie d'archive des dépôts de Jeff Sackmann (retirés de GitHub)
_arbre = None


def arbre():
    global _arbre
    if _arbre is None:
        h = dict(UA)
        import os
        if os.environ.get("GITHUB_TOKEN"):
            h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        req = urllib.request.Request(f"https://api.github.com/repos/{ARCH}/git/trees/HEAD?recursive=1", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                j = json.loads(r.read().decode())
            _arbre = [t["path"] for t in j.get("tree", []) if t.get("type") == "blob"]
            try:
                json.dump(_arbre, open("tennis_chemins.json", "w"))
            except Exception:
                pass
            diag.append(f"archive : {len(_arbre)} fichiers listés" + (" (liste tronquée)" if j.get("truncated") else ""))
        except Exception as e:
            try:
                _arbre = json.load(open("tennis_chemins.json"))
                diag.append(f"archive : liste GitHub indisponible ({e}), liste gardée en mémoire utilisée")
            except Exception:
                _arbre = []
                erreurs.append(f"archive (liste des fichiers) : {e}")
    return _arbre


def charge(tour):
    rows, ok, ko = [], [], []
    chemins = {}
    for p in arbre():
        m = re.search(rf"(?:^|/){tour}_matches_(\d{{4}})\.csv$", p)
        if m:
            chemins[int(m.group(1))] = p
    if not chemins and not _arbre:
        chemins = {y: f"{tour}/{tour}_matches_{y}.csv" for y in range(ANNEE - 11, ANNEE + 1)}
        diag.append(f"{tour} : noms de fichiers devinés ({tour}/{tour}_matches_AAAA.csv)")
    if not chemins and _arbre:
        diag.append(f"{tour} : aucun fichier *_matches_AAAA.csv dans l'archive, exemples : " + ", ".join(_arbre[:8]))
    for y in range(ANNEE - 11, ANNEE + 1):
        f = f"{tour}_matches_{y}.csv"
        urls = []
        if y in chemins:
            urls.append(f"https://raw.githubusercontent.com/{ARCH}/HEAD/{chemins[y]}")
        urls += [f"https://raw.githubusercontent.com/JeffSackmann/tennis_{tour}/master/{f}"]
        txt, err = None, None
        for u in urls:
            try:
                txt = get(u)
                break
            except Exception as e:
                err = f"{e}"
        if txt is None:
            ko.append(f"{y} ({err})" if y in chemins or y < ANNEE - 1 else f"{y}")
            continue
        ok.append(y)
        rows += list(csv.DictReader(io.StringIO(txt)))
    ex = {}
    for p in arbre():
        mx = re.search(rf"(?:^|/){tour}_matches_(qual_chall|futures|qual_itf)_(\d{{4}})\.csv$", p)
        if mx and int(mx.group(2)) >= ANNEE - 5:
            ex[(mx.group(1), int(mx.group(2)))] = p
    nx, kx = 0, []
    for (kind, y), p in sorted(ex.items()):
        try:
            txt = get(f"https://raw.githubusercontent.com/{ARCH}/HEAD/{p}")
            rr = list(csv.DictReader(io.StringIO(txt)))
            for r in rr:
                r["_x"] = "1"
            rows += rr
            nx += len(rr)
        except Exception as e:
            kx.append(f"{kind} {y} ({e})")
    diag.append(f"{tour} : fichiers Challenger/ITF/qualifications : {len(ex)} trouvés, {nx} matchs ajoutés" + (", erreurs : " + ", ".join(kx[:4]) if kx else ""))
    diag.append(f"{tour} : années chargées {ok[0] if ok else '-'}..{ok[-1] if ok else '-'} ({len(ok)}), manquantes : " + (", ".join(ko[:6]) or "aucune"))
    return rows


def flip(sc):
    return re.sub(r"(\d+)-(\d+)", lambda m: f"{m.group(2)}-{m.group(1)}", sc)


def sets_of(sc, gagnant):
    out = []
    for a, b, t in re.findall(r"(\d+)-(\d+)(?:\((\d+)\))?", sc or ""):
        a, b = int(a), int(b)
        out.append((a, b, t != "") if gagnant else (b, a, t != ""))
    return out


def complet(s):
    return max(s[0], s[1]) >= 6 and (abs(s[0] - s[1]) >= 2 or max(s[0], s[1]) == 7)


STK = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced")
STN = ("ace", "df", "svpt", "s1in", "s1won", "s2won", "svgms", "bps", "bpf")


def stats(r, p):
    v = [fl(r.get(f"{p}_{k}")) for k in STK]
    if any(x is None for x in v) or not v[2]:
        return None
    return dict(zip(STN, v))


def prepare(rows, tour):
    ms = []
    for r in rows:
        sc = (r.get("score") or "").strip()
        td = r.get("tourney_date") or ""
        if not sc or "W/O" in sc or "DEF" in sc or len(td) != 8:
            continue
        bo = int(fl(r.get("best_of")) or 3)
        ms.append(dict(
            ts=td, mn=int(fl(r.get("match_num")) or 0), ro=ORD.get(r.get("round"), 3), rd=r.get("round") or "",
            tn=r.get("tourney_name") or "", lv=r.get("tourney_level") or "", surf=SURF.get(r.get("surface"), "hard"),
            bo=bo, sc=sc, ret="RET" in sc,
            wid=tour + (r.get("winner_id") or ""), lid=tour + (r.get("loser_id") or ""),
            wn=r.get("winner_name") or "", ln=r.get("loser_name") or "",
            wrk=fl(r.get("winner_rank")), lrk=fl(r.get("loser_rank")),
            wioc=r.get("winner_ioc") or "", lioc=r.get("loser_ioc") or "",
            wh=r.get("winner_hand") or "", lh=r.get("loser_hand") or "",
            wht=fl(r.get("winner_ht")), lht=fl(r.get("loser_ht")),
            wag=fl(r.get("winner_age")), lag=fl(r.get("loser_age")),
            wst=stats(r, "w"), lst=stats(r, "l"), x=1 if r.get("_x") else 0))
    ms.sort(key=lambda m: (m["ts"], m["ro"], m["mn"]))
    return ms


def elos(ms):
    E, C, ES, CS = defaultdict(lambda: 1500.0), defaultdict(int), defaultdict(lambda: 1500.0), defaultdict(int)
    for m in ms:
        w, l, s = m["wid"], m["lid"], m["surf"]
        for Ed, Cd, kw, kl in ((E, C, w, l), (ES, CS, (w, s), (l, s))):
            ew = 1 / (1 + 10 ** ((Ed[kl] - Ed[kw]) / 400))
            Kw = max(20, 250 / ((Cd[kw] + 5) ** 0.4))
            Kl = max(20, 250 / ((Cd[kl] + 5) ** 0.4))
            Ed[kw] += Kw * (1 - ew)
            Ed[kl] -= Kl * (1 - ew)
            Cd[kw] += 1
            Cd[kl] += 1
    return E, ES, CS


def par_joueur(ms):
    P, info, H, names = defaultdict(list), {}, defaultdict(list), {}
    for m in ms:
        for cote in ("w", "l"):
            pid, opp = (m["wid"], m["lid"]) if cote == "w" else (m["lid"], m["wid"])
            gag = cote == "w"
            on = m["ln"] if gag else m["wn"]
            P[pid].append(dict(
                d=m["ts"], tn=m["tn"], lv=m["lv"], surf=m["surf"], rd=m["rd"], bo=m["bo"], w=gag,
                opp=on, oid=opp, ork=m["lrk"] if gag else m["wrk"], rk=m["wrk"] if gag else m["lrk"],
                oh=(m["lh"] if gag else m["wh"]) or "", x=m.get("x", 0), ec=m.get("ec", 0),
                sc=m["sc"] if gag else flip(m["sc"]), sets=sets_of(m["sc"], gag), ret=m["ret"],
                st=m["wst"] if gag else m["lst"], ost=m["lst"] if gag else m["wst"]))
            info[pid] = dict(
                n=m["wn"] if gag else m["ln"], ioc=m["wioc"] if gag else m["lioc"],
                rk=m["wrk"] if gag else m["lrk"], h=m["wh"] if gag else m["lh"],
                ht=m["wht"] if gag else m["lht"], ag=m["wag"] if gag else m["lag"], d=m["ts"])
            names[pid] = info[pid]["n"]
        H[tuple(sorted((m["wid"], m["lid"])))].append(m)
    return P, info, H, names


# ------------------------------------------------------------------ agrégats
def agg(rs):
    o = {"n": len(rs), "w": sum(1 for r in rs if r["w"])}
    o["l"] = o["n"] - o["w"]
    S = [r for r in rs if r["st"] and r["ost"]]
    o["ns"] = len(S)

    def sm(k, src="st"):
        return sum(r[src][k] for r in S)

    if S:
        sv, s1, svg, bpf, bps = sm("svpt"), sm("s1in"), sm("svgms"), sm("bpf"), sm("bps")
        osv, o1, o1w, o2w = sm("svpt", "ost"), sm("s1in", "ost"), sm("s1won", "ost"), sm("s2won", "ost")
        osg, obf, obs = sm("svgms", "ost"), sm("bpf", "ost"), sm("bps", "ost")
        o.update(
            hold=pc(svg - (bpf - bps), svg), ace=pc(sm("ace"), sv), df=pc(sm("df"), sv), f1in=pc(s1, sv),
            f1w=pc(sm("s1won"), s1), f2w=pc(sm("s2won"), sv - s1), bps=pc(bps, bpf),
            rgw=pc(obf - obs, osg), rpw=pc(osv - o1w - o2w, osv), r1w=pc(o1 - o1w, o1),
            r2w=pc(osv - o1 - o2w, osv - o1), bpc=pc(obf - obs, obf))
    tbw = tbl = decw = decl = s1w = s1n = 0
    w1, l1 = [0, 0], [0, 0]
    gw = gl = nsets = tbsets = tbm = three = bo3 = sec = wins = 0
    for r in rs:
        sets = r["sets"]
        cs = [s for s in sets if complet(s)]
        gw += sum(s[0] for s in sets)
        gl += sum(s[1] for s in sets)
        nsets += len(sets)
        tb = [s for s in sets if s[2]]
        tbsets += len(tb)
        tbm += 1 if tb else 0
        for s in tb:
            if s[0] > s[1]:
                tbw += 1
            else:
                tbl += 1
        need = (r["bo"] + 1) // 2
        if cs:
            gagne1 = cs[0][0] > cs[0][1]
            s1n += 1
            s1w += 1 if gagne1 else 0
            (w1 if gagne1 else l1)[0 if r["w"] else 1] += 1
        if len(cs) == 2 * need - 1:
            if r["w"]:
                decw += 1
            else:
                decl += 1
        if r["bo"] == 3:
            bo3 += 1
            three += 1 if len(cs) == 3 else 0
        if r["w"]:
            wins += 1
            sec += 1 if (len(cs) == need and all(s[0] > s[1] for s in cs)) else 0
    n = len(rs)
    o.update(tbw=tbw, tbl=tbl, decw=decw, decl=decl, s1=pc(s1w, s1n), w1=w1, l1=l1,
             gpm=round((gw + gl) / n, 1) if n else None, gps=round((gw + gl) / nsets, 1) if nsets else None,
             gws=round(gw / nsets, 1) if nsets else None,
             marg=round((gw - gl) / n, 1) if n else None, tbs=pc(tbsets, nsets), tbm=pc(tbm, n),
             tbp=pc(tbw, tbw + tbl), three=pc(three, bo3), sec=pc(sec, wins))
    return o


NOTE_STATS = ("hold", "ace", "df", "f1in", "f1w", "f2w", "bps", "rgw", "rpw", "r1w", "r2w", "bpc", "tbp")
BAS = ("df",)


# Notes « à niveau d'adversaires égal » : on corrige chaque statistique de ce que les adversaires concèdent d'habitude.
# stat du joueur -> (donnée de l'adversaire, transformation) ; une statistique absente de la liste n'est pas corrigée.
CONC = {"hold": ("rgw", 1), "ace": ("cace", 0), "f1w": ("r1w", 1), "f2w": ("r2w", 1), "bps": ("bpc", 1),
        "rgw": ("hold", 1), "r1w": ("f1w", 1), "r2w": ("f2w", 1), "bpc": ("bps", 1), "rpw": ("spw", 1)}
BASE, MC = {}, {}


def base_joueur(R, cut):
    rs = [r for r in R if r["d"] >= cut and r["st"] and r["ost"]]
    if len(rs) < 5:
        return None
    a = agg(rs)
    svp = sum(r["st"]["svpt"] for r in rs)
    osv = sum(r["ost"]["svpt"] for r in rs)
    if not svp or not osv:
        return None
    b = {k: a.get(k) for k in ("hold", "f1w", "f2w", "bps", "rgw", "r1w", "r2w", "bpc")}
    b["cace"] = 100.0 * sum(r["ost"]["ace"] for r in rs) / osv
    b["spw"] = 100.0 * sum(r["st"]["s1won"] + r["st"]["s2won"] for r in rs) / svp
    return b if all(v is not None for v in b.values()) else None


def prepare_base(P, cut):
    """BASE[pid] : ce que chaque joueur réussit / concède (2 ans) ; MC[stat] : moyenne du circuit de ce que les adversaires concèdent."""
    BASE.clear()
    MC.clear()
    for pid, R in P.items():
        b = base_joueur(R, cut)
        if b:
            BASE[pid] = b
    for k, (ok, inv) in CONC.items():
        v = [(100 - b[ok]) if inv else b[ok] for b in BASE.values()]
        if v:
            MC[k] = sum(v) / len(v)


def adj_vals(rs, a):
    """Valeurs corrigées du niveau des adversaires rencontrés (par match)."""
    out = {}
    for k, (ok, inv) in CONC.items():
        if a.get(k) is None or k not in MC:
            continue
        cs = []
        for r in rs:
            if r["st"] and r["ost"]:
                b = BASE.get(r["oid"])
                cs.append(((100 - b[ok]) if inv else b[ok]) if b else MC[k])
        if cs:
            out[k] = a[k] + (MC[k] - sum(cs) / len(cs))
    return out


KSH = 8  # prudence : avec peu de matchs, la valeur est ramenée vers la moyenne du circuit


def shr(v, m, ns):
    return v if m is None else m + (v - m) * ns / (ns + KSH)


def distribs(P, cut):
    brut = defaultdict(list)
    D = defaultdict(list)
    for pid, R in P.items():
        rs0 = [r for r in R if r["d"] >= cut and not r["x"]]
        a = agg(rs0)
        if a["ns"] >= 8:
            av = adj_vals(rs0, a)
            for k in NOTE_STATS:
                if k != "tbp" and a.get(k) is not None:
                    brut[k].append((av.get(k, a[k]), a["ns"]))
        if a["tbw"] + a["tbl"] >= 4 and a.get("tbp") is not None:
            D["tbp"].append(a["tbp"])
        if a["decw"] + a["decl"] >= 4:
            D["dec"].append(100.0 * a["decw"] / (a["decw"] + a["decl"]))
    moy = {}
    for k, L in brut.items():
        moy[k] = sum(v for v, _ in L) / len(L)
        D[k] = [shr(v, moy[k], n) for v, n in L]
    for k in D:
        D[k].sort()
    D["_m"] = moy
    return D


def note(D, k, v):
    if v is None or k not in D or len(D[k]) < 20:
        return None
    pos = 100.0 * bisect.bisect_left(D[k], v) / len(D[k])
    return int(round(100 - pos if k in BAS else pos))


def bloc(rs, D):
    a = agg(rs)
    av = adj_vals(rs, a)
    mo = D.get("_m", {})
    a["no"] = {k: (note(D, k, shr(av.get(k, a.get(k)), mo.get(k), a["ns"]) if a.get(k) is not None else None) if a["ns"] >= 4 else None)
               for k in NOTE_STATS}
    dn = a["decw"] + a["decl"]
    a["no"]["dec"] = note(D, "dec", 100.0 * a["decw"] / dn) if dn >= 3 else None
    a["no"]["tbp"] = note(D, "tbp", a["tbp"]) if a["tbw"] + a["tbl"] >= 3 else None
    return a


def jd(d):
    return dt.date(int(d[:4]), int(d[4:6]), int(d[6:8]))


def wl(rs):
    w = sum(1 for r in rs if r["w"])
    return [w, len(rs) - w]


def ligne(r):
    return [r["d"], r["opp"], r["ork"], 1 if r["w"] else 0, r["sc"], r["surf"], r["tn"], r["lv"], r["rd"]]


def fiche(pid, P, info, E, ES, CS, surf, cut52, cut3y, tkey, D, moy_ace):
    R = P[pid]
    an = [r for r in R if r["d"] >= cut52]
    sf = [r for r in R if r["surf"] == surf and r["d"] >= cut3y]
    I = info[pid]
    last = R[::-1]
    poids = [0.9 ** i for i in range(min(20, len(last)))]
    idx = round(100 * sum(p * (1 if last[i]["w"] else 0) for i, p in enumerate(poids)) / sum(poids), 1) if poids else None
    roll = []
    for i in range(max(0, len(R) - 30), len(R)):
        fen = R[max(0, i - 19): i + 1]
        if len(fen) >= 8:
            roll.append(round(100 * sum(1 for r in fen if r["w"]) / len(fen)))
    saisons = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in R:
        y = r["d"][:4]
        for k in ("t", r["surf"]):
            saisons[y][k][0 if r["w"] else 1] += 1
    tour = defaultdict(list)
    for r in R:
        if norm(r["tn"]) == tkey and tkey:
            tour[r["d"][:4]].append(r)
    car = {}
    for s in ("hard", "clay", "grass", "carpet"):
        x = wl([r for r in R if r["surf"] == s])
        if x[0] + x[1]:
            car[s] = x
    St = [r for r in last if r["st"]]
    ac20 = [[r["d"], r["opp"], int(r["st"]["ace"]), r["surf"], r["bo"]] for r in St[:20]]
    ac_s = [r for r in St if r["surf"] == surf][:20]
    ac_base = ac_s if len(ac_s) >= 8 else St[:20]
    vals = [r["st"]["ace"] / (r["bo"] / 3.0) for r in ac_base]
    rate = sum(vals) / len(vals) if vals else None
    var = (sum((v - rate) ** 2 for v in vals) / max(1, len(vals) - 1)) if vals else None
    conc = [r["ost"]["ace"] / (r["bo"] / 3.0) for r in [x for x in an if x["st"] and x["ost"]]]
    conc_m = sum(conc) / len(conc) if len(conc) >= 5 else None
    vh = {"R": [0, 0], "L": [0, 0]}
    fo, ou = [0, 0], [0, 0]
    for r in R:
        if r["oh"] in vh:
            vh[r["oh"]][0 if r["w"] else 1] += 1
        if r["rk"] and r["ork"] and r["rk"] != r["ork"]:
            (fo if r["rk"] < r["ork"] else ou)[0 if r["w"] else 1] += 1
    rkd = {}
    for r in R:
        if r["d"] >= cut52 and r["rk"] and not r["ec"]:
            rkd[r["d"]] = int(r["rk"])
    return {
        "rks": [[d, v] for d, v in sorted(rkd.items())],
        "vh": vh, "fo": fo, "ou": ou,
        "n": I["n"], "ioc": I["ioc"], "rk": I["rk"], "h": I["h"], "ht": I["ht"], "ag": I["ag"],
        "ea": round(E[pid]), "es": round(ES[(pid, surf)]), "ns": CS[(pid, surf)], "idx": idx,
        "l20": [ligne(r) for r in last[:20]],
        "f": {"10": wl(last[:10]), "20": wl(last[:20]), "an": wl(an),
              "sf": wl([r for r in an if r["surf"] == surf]), "t50": wl([r for r in an if r["ork"] and r["ork"] <= 50])},
        "roll": roll,
        "sais": {y: {k: v for k, v in d.items()} for y, d in sorted(saisons.items(), reverse=True)},
        "car": car,
        "tr": {y: [wl(x), [[r["rd"], r["opp"], r["ork"], 1 if r["w"] else 0, r["sc"]] for r in x]]
               for y, x in sorted(tour.items(), reverse=True)},
        "st": {"an": bloc(an, D), "sf": bloc(sf, D), "car": bloc(R, D)},
        "ac10": [[r["d"], r["opp"], int(r["st"]["ace"]) if r["st"] else None, r["surf"], r["bo"]] for r in last[:10]],
        "acs": next((i for i, r in enumerate(last) if r["st"]), len(last)),
        "ac": ac20, "acr": rate, "acv": var, "acc": conc_m,
        "dsf": len(sf), "dan": len(an),
    }


# ------------------------------------------------------------------ styles de jeu
def cls_style(a, h, r):
    """a, h, r : rang centile (0-100) en aces, en jeux de service tenus, en retour."""
    if h >= 70 and r >= 70:
        return "Complet"
    if a >= 80 and r < 55:
        return "Gros serveur"
    if a >= 65 and r >= 55:
        return "Serveur-attaquant"
    if r >= 65 and a < 50:
        return "Relanceur"
    if a < 40 and h < 50:
        return "Défenseur"
    return "Attaquant de fond"


def styles(P, cut):
    """Style de chaque joueur, déduit de ses statistiques de service/retour (deux ans) comparées au reste du circuit."""
    V = {}
    for pid, R in P.items():
        rs = [r for r in R if r["d"] >= cut and r["st"] and r["ost"]]
        if len(rs) < 12:
            continue
        a = agg(rs)
        if any(a.get(k) is None for k in ("ace", "hold", "rgw", "rpw")):
            continue
        V[pid] = (a["ace"], a["hold"], (a["rgw"] + a["rpw"]) / 2.0)
    if len(V) < 30:
        return {}
    cols = [sorted(v[i] for v in V.values()) for i in range(3)]

    def cen(i, x):
        return round(100.0 * bisect.bisect_left(cols[i], x) / len(cols[i]))
    out = {}
    for pid, v in V.items():
        a, h, r = cen(0, v[0]), cen(1, v[1]), cen(2, v[2])
        out[pid] = {"s": cls_style(a, h, r), "a": a, "h": h, "r": r}
    return out


def perf_style(pid, sty, P, ST, surf, cut3y):
    rs = [r for r in P[pid] if r["d"] >= cut3y and ST.get(r["oid"], {}).get("s") == sty]
    sf = [r for r in rs if r["surf"] == surf]
    return {"g": wl(rs), "s": wl(sf),
            "l": [[r["d"], r["opp"], 1 if r["w"] else 0, r["sc"], r["surf"]] for r in rs[::-1][:10]]}


# ------------------------------------------------------------------ ESPN
VUS, VUS2, ODDS_EX, EXPOST = set(), set(), [], []


def espn(tour, jour):
    d = f"{jour:%Y%m%d}"
    urls = [f"https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard?dates={d}",
            f"https://site.web.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard?dates={d}",
            f"https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard?dates={d}&lang=en&region=us"]
    j, err = None, None
    for u in urls:
        try:
            j = json.loads(get(u, 30, BROW))
            break
        except Exception as e:
            err = f"{e} ({u.split('/')[2]})"
    if j is None:
        raise RuntimeError(err)
    out = []
    for ev in j.get("events", []):
        tn = ev.get("name") or ev.get("shortName") or ""
        grs = ev.get("groupings") or []
        if not grs and ev.get("competitions"):
            grs = [{"grouping": {"slug": ""}, "competitions": ev.get("competitions")}]
        if re.search(r"cup|united|davis|team|atp finals|masters", tn, re.I):
            VUS2.add(f"{jour:%d/%m} {tn} [{len(grs)} tableaux]")
        VUS.add(f"{tn} [{','.join(sorted({((g.get('grouping') or {}).get('slug') or '-') for g in grs}))}]")
        for gr in grs:
            slug = ((gr.get("grouping") or {}).get("slug") or "").lower()
            if "doubles" in slug:
                continue
            circuit = "wta" if slug.startswith("women") else "atp" if slug.startswith("men") else None
            if circuit is not None and circuit != tour:
                continue
            if circuit is None and "singles" not in slug and slug not in ("", "mixed") and "mixed" not in slug:
                continue
            for c in gr.get("competitions", []) or []:
                cps = sorted(c.get("competitors", []) or [], key=lambda x: x.get("order", 0))
                if len(cps) != 2:
                    continue
                noms = []
                for x in cps:
                    a = x.get("athlete") or {}
                    noms.append(a.get("displayName") or a.get("fullName") or a.get("shortName") or "")
                if not all(noms) or any(n.strip().upper() in ("TBD", "BYE", "TBA") for n in noms):
                    continue
                if c.get("odds") and not ODDS_EX:
                    ODDS_EX.append(json.dumps(c.get("odds"), ensure_ascii=False)[:600])
                st = ((c.get("status") or {}).get("type") or {})
                ls = []
                for x in cps:
                    ls.append([int(v.get("value", 0)) for v in (x.get("linescores") or []) if v.get("value") is not None])
                score = " ".join(f"{a}-{b}" for a, b in zip(ls[0], ls[1])) if ls[0] and ls[1] else ""
                win = [bool(x.get("winner")) for x in cps]
                if st.get("state") == "post" and not EXPOST and ev.get("id") and c.get("id"):
                    EXPOST.append((tour, str(ev.get("id")), str(c.get("id")), [str(x.get("id") or "") for x in cps]))
                out.append(dict(
                    id=str(c.get("id") or ""), tn=tn, t=c.get("date") or c.get("startDate") or "",
                    rd=((c.get("round") or {}).get("displayName") or ""), etat=st.get("state") or "pre",
                    noms=noms, score=score, gagnant=(0 if win[0] else 1 if win[1] else None),
                    court=((c.get("venue") or {}).get("court") or ""), amb=circuit is None))
    out.extend(uc_matchs(jour))
    return out


UCC = {}


def gj(u):
    return json.loads(get(u.replace("http://", "https://"), 30, BROW))


def uc_charge():
    """United Cup : absente du programme ESPN classique, lue via l'API 'core' (événement 918-ANNÉE)."""
    out, cache = [], {}

    def ref(x):
        if isinstance(x, dict) and set(x.keys()) <= {"$ref"} and x.get("$ref"):
            u = x["$ref"]
            if u not in cache:
                cache[u] = gj(u)
            return cache[u]
        return x

    ev = None
    for lg in ("atp", "wta"):
        try:
            ev = gj(f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/{lg}/events/918-{MAINT.year}?lang=en&region=us")
            break
        except Exception as e:
            erreurs.append(f"UC core {lg} : {str(e)[:80]}")
    if not ev:
        return out
    nom = ev.get("name") or "United Cup"
    cs = ev.get("competitions")
    items = []
    try:
        if isinstance(cs, dict) and cs.get("$ref"):
            u = cs["$ref"] + ("&" if "?" in cs["$ref"] else "?") + "limit=300"
            items = gj(u).get("items", [])
        elif isinstance(cs, list):
            items = cs
    except Exception as e:
        erreurs.append(f"UC competitions : {str(e)[:80]}")
    lo, hi = (MAINT - dt.timedelta(days=1)).strftime("%Y-%m-%d"), (MAINT + dt.timedelta(days=7)).strftime("%Y-%m-%d")
    vus_type, n_fen, ech = set(), 0, []
    for it in items:
        try:
            c = ref(it)
            d = (c.get("date") or c.get("startDate") or "")
            if not d or d[:10] < lo or d[:10] > hi:
                continue
            n_fen += 1
            typ = json.dumps(c.get("type") or "").lower() + str(c.get("description") or "").lower() + str(c.get("note") or "").lower()
            vus_type.add(typ[:60])
            cps = ref(c.get("competitors")) if isinstance(c.get("competitors"), dict) else c.get("competitors")
            if isinstance(cps, dict):
                cps = cps.get("items", [])
            cps = [ref(x) for x in (cps or [])]
            cps = sorted(cps, key=lambda x: x.get("order", 0) if isinstance(x, dict) else 0)
            if len(cps) != 2 or any(not isinstance(x, dict) or "athlete" not in x for x in cps):
                if len(ech) < 3:
                    ech.append(f"[{typ[:40]}] n={len(cps)} comp={','.join(list(c.keys())[:18])} c0={json.dumps(cps[0], ensure_ascii=False)[:420] if cps else '-'}")
                continue
            noms = []
            for x in cps:
                a = ref(x["athlete"])
                noms.append(a.get("displayName") or a.get("fullName") or a.get("shortName") or "")
            if not all(noms) or any(n.upper() in ("TBD", "BYE", "TBA") for n in noms):
                continue
            st = c.get("status")
            try:
                st = ref(st) if isinstance(st, dict) else st
            except Exception:
                st = None
            etat = (((st or {}).get("type") or {}).get("state")) or ("pre" if d > MAINT.strftime("%Y-%m-%dT%H:%M") else "in")
            win = [bool(x.get("winner")) for x in cps]
            rd = c.get("round") if isinstance(c.get("round"), str) else ((c.get("round") or {}).get("displayName") or "")
            out.append(dict(id="uc" + str(c.get("id") or len(out)), tn=nom, t=d, rd=rd, etat=etat, noms=noms, score="",
                            gagnant=(0 if win[0] else 1 if win[1] else None), court="", amb=True))
        except Exception as e:
            erreurs.append(f"UC compétition : {str(e)[:80]}")
            if len(erreurs) > 12:
                break
    diag.append(f"UC core : {len(items)} compétitions, {n_fen} dans la fenêtre de dates, {len(out)} matchs de simple retenus"
                + ("" if out else " | types : " + " ; ".join(sorted(t[:45] for t in vus_type))[:300] + " | ÉCHANTILLONS : " + " || ".join(ech)))
    return out


def uc_matchs(jour):
    if "all" not in UCC:
        try:
            UCC["all"] = uc_charge()
        except Exception as e:
            UCC["all"] = []
            erreurs.append(f"UC : {str(e)[:100]}")
    k = f"{jour:%Y-%m-%d}"
    return [c for c in UCC["all"] if c["t"][:10] == k]


def sonde_stats():
    """Diagnostic : ESPN fournit-il des statistiques (aces...) pour un match terminé ? Rien n'est utilisé ailleurs."""
    if not EXPOST:
        diag.append("sonde stats : aucun match terminé vu")
        return
    tour, eid, cid, pids = EXPOST[0]
    B = f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/{tour}/events/{eid}/competitions/{cid}"
    essais = [B + "?lang=en&region=us"]
    for p in pids[:1]:
        if p:
            essais += [f"{B}/competitors/{p}/statistics?lang=en&region=us", f"{B}/competitors/{p}?lang=en&region=us"]
    essais += [f"https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/summary?event={cid}",
               f"https://site.web.api.espn.com/apis/site/v2/sports/tennis/{tour}/summary?event={eid}"]
    for u in essais:
        try:
            t = get(u, 20, BROW)
            ks = ""
            try:
                j = json.loads(t)
                ks = " clés=" + ",".join(list(j.keys())[:25]) if isinstance(j, dict) else ""
            except Exception:
                pass
            diag.append("sonde stats OK " + u.split("espn.com")[1][:110] + ks + " | " + ("ACE" if re.search(r"ace", t, re.I) else "pas d'ace") + " | " + t[:220].replace("\n", " "))
        except Exception as e:
            diag.append("sonde stats échec " + u.split("espn.com")[1][:110] + " : " + str(e)[:60])


def sonde_stats2():
    """Diagnostic : autres adresses ESPN possibles pour les statistiques de match (aces). Rien n'est utilisé ailleurs."""
    if not EXPOST:
        diag.append("sonde stats2 : aucun match terminé vu")
        return
    tour, eid, cid, pids = EXPOST[0]
    B = f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/{tour}/events/{eid}/competitions/{cid}"
    essais = []
    try:
        cj = json.loads(get(B + "?lang=en&region=us", 20, BROW))
        for k in ("statsSource", "linescoreSource", "gameSource"):
            v = cj.get(k)
            diag.append(f"sonde stats2 {k} = {json.dumps(v)[:200]}")
            if isinstance(v, dict) and v.get("$ref"):
                essais.append(v["$ref"].replace("http://", "https://"))
    except Exception as e:
        diag.append("sonde stats2 compétition : " + str(e)[:80])
    for suf in ("/status", "/plays?limit=5", "/details?limit=5", "/situation", "/competitors/%s/linescores" % (pids[0] if pids else "0")):
        essais.append(B + suf + ("&" if "?" in suf else "?") + "lang=en&region=us")
    essais += [f"https://site.web.api.espn.com/apis/site/v2/sports/tennis/summary?event={cid}",
               f"https://site.api.espn.com/apis/site/v2/sports/tennis/summary?event={cid}",
               f"https://site.web.api.espn.com/apis/site/v2/sports/tennis/{tour}/summary?event={cid}&region=us&lang=en",
               f"https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard/{cid}",
               f"https://cdn.espn.com/core/tennis/match?gameId={cid}&xhr=1",
               f"https://site.web.api.espn.com/apis/v2/sports/tennis/{tour}/events/{eid}/competitions/{cid}/boxscore"]
    for u in essais:
        try:
            t = get(u, 20, BROW)
            diag.append("sonde stats2 OK " + re.sub(r"^https?://", "", u)[:120] + " | " + ("ACE" if re.search(r"ace", t, re.I) else "pas d'ace") + " | " + t[:200].replace("\n", " "))
        except Exception as e:
            diag.append("sonde stats2 échec " + re.sub(r"^https?://", "", u)[:120] + " : " + str(e)[:50])


def sonde_uc():
    """Essais (diagnostic) : où ESPN range-t-il la United Cup ? Résultats dans le diag, rien n'est utilisé ailleurs."""
    jour = (MAINT.date() + dt.timedelta(days=1)).strftime("%Y%m%d")
    essais = [
        f"https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard?dates={jour}&limit=200",
        f"https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard?tournamentId=918&dates={jour}",
        f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/atp/events/918-{MAINT.year}",
        f"https://sports.core.api.espn.com/v2/sports/tennis/leagues/wta/events/918-{MAINT.year}",
        f"https://site.api.espn.com/apis/site/v2/sports/tennis/scoreboard?dates={jour}",
    ]
    for u in essais:
        try:
            t = get(u, 20, BROW)
            diag.append("sonde UC OK " + u.split("espn.com")[1][:90] + " : " + t[:150].replace("\n", " "))
        except Exception as e:
            diag.append("sonde UC échec " + u.split("espn.com")[1][:90] + " : " + str(e)[:60])


def meteo(lat, lon, iso):
    try:
        d = iso[:10]
        url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&hourly=temperature_2m,"
               "relative_humidity_2m,wind_speed_10m,wind_gusts_10m&timezone=UTC&start_date=%s&end_date=%s") % (lat, lon, d, d)
        j = json.loads(get(url, 20))
        h = int(iso[11:13]) + (1 if int(iso[14:16] or 0) >= 30 else 0)
        h = min(h, 23)
        H = j["hourly"]
        return {"t": round(H["temperature_2m"][h]), "h": round(H["relative_humidity_2m"][h]),
                "v": round(H["wind_speed_10m"][h]), "r": round(H["wind_gusts_10m"][h]), "hr": h}
    except Exception:
        return None


# ------------------------------------------------------------------ principal
EXTRA = "tennis_extra.json"


def trouveur(P, names):
    lim = (MAINT.date() - dt.timedelta(days=900)).strftime("%Y%m%d")
    idx, der, idx2, init, act = {}, {}, {}, defaultdict(list), []
    for pid, R in P.items():
        if R[-1]["d"] >= lim:
            k = norm(names[pid])
            if k not in idx or R[-1]["d"] >= der.get(k, ""):
                idx[k], der[k] = pid, R[-1]["d"]
            idx2.setdefault(tkn(names[pid]), []).append(pid)
            parts = names[pid].split()
            if len(parts) >= 2:
                init[norm(parts[-1]) + norm(parts[0])[:1]].append(pid)
                act.append((pid, {norm(x) for x in parts}))

    def f(nm):
        pid = idx.get(norm(nm))
        if pid is None and len(idx2.get(tkn(nm), [])) == 1:
            pid = idx2[tkn(nm)][0]
        parts = nm.split()
        if pid is None and len(parts) >= 2:
            cand = init.get(norm(parts[-1]) + norm(parts[0])[:1], [])
            pid = cand[0] if len(cand) == 1 else None
        if pid is None and len(parts) >= 2:
            tk = {norm(x) for x in parts}
            cand = [p for p, t in act if len(t) >= 2 and len(tk) >= 2 and (t <= tk or tk <= t)]
            pid = cand[0] if len(cand) == 1 else None
        return pid
    return f


TMLB = "https://stats.tennismylife.org/data/"
HFB = "https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/resolve/main/"


def nom_hf(n):
    """« Sinner J. » -> « J. Sinner » (le format attendu par le trouveur)."""
    m = re.match(r"^(.+?)\s+((?:[A-Z]\.\s?)+)$", (n or "").strip())
    return f"{m.group(2).strip()} {m.group(1)}" if m else (n or "")


def tml(tour, ms):
    """Ajoute, avec leurs statistiques de service (aces...), les matchs parus depuis la fin de la base Sackmann.
    Source 1 : TennisMyLife (mise à jour quotidienne, usage non commercial). Source 2 (secours) : jeu de données Hugging Face (hebdomadaire)."""
    base_last = max((m["ts"] for m in ms if not m.get("x")), default="0")
    sources = []
    for y in (ANNEE - 1, ANNEE):
        if tour == "atp":
            sources.append(("TML", [f"{TMLB}{y}.csv"], y, False))
        else:
            sources.append(("TML", [f"{TMLB}{y}_wta.csv", f"{TMLB}wta_{y}.csv", f"{TMLB}{y}wta.csv"], y, False))
    rows, vus = [], []
    for nom, urls, y, hf in sources:
        got = None
        for u in urls:
            try:
                got = get(u, 90, BROW)
                break
            except Exception as e:
                err = str(e)[:50]
        if got is None:
            diag.append(f"{tour} : {nom} {y} indisponible ({err})")
            continue
        rr = list(csv.DictReader(io.StringIO(got)))
        rows += [r for r in rr if (r.get("tourney_date") or "") >= base_last]
        vus.append(f"{nom} {y}: {len(rr)}")
    if not any(v.startswith("TML") for v in vus):
        try:
            rr = list(csv.DictReader(io.StringIO(get(f"{HFB}{tour}_matches_{ANNEE - 1}.csv", 90, BROW))))
            for r in rr:
                r["winner_name"], r["loser_name"] = nom_hf(r.get("winner_name")), nom_hf(r.get("loser_name"))
                r["_hf"] = "1"
            rows += [r for r in rr if (r.get("tourney_date") or "") >= base_last]
            vus.append(f"HF {ANNEE - 1}: {len(rr)}")
        except Exception as e:
            diag.append(f"{tour} : source de secours indisponible ({str(e)[:50]})")
    if not rows:
        diag.append(f"{tour} : aucune source de stats récentes ({', '.join(vus) or 'rien'})")
        return ms
    P, info, H, names = par_joueur(ms)
    trouve = trouveur(P, names)
    paires = {(frozenset((m["wid"], m["lid"])), m["ts"]) for m in ms if m["ts"] >= base_last}
    paires_s = {frozenset((m["wid"], m["lid"])) for m in ms if m["ts"] >= base_last}
    ok_nom = {}

    def ident(nm):
        if nm not in ok_nom:
            pid = trouve(nm)
            ok_nom[nm] = pid or tour + "X" + norm(nm)[:40]
        return ok_nom[nm]
    neufs, inconnus = [], set()
    for r in rows:
        w, l = ident(r.get("winner_name") or ""), ident(r.get("loser_name") or "")
        if frozenset((w, l)) in paires_s:
            continue
        for q, pid in (("winner", w), ("loser", l)):
            if pid.startswith(tour + "X"):
                inconnus.add(r.get(q + "_name"))
            r[q + "_id"] = pid[len(tour):]
        neufs.append(r)
    if not neufs:
        diag.append(f"{tour} : stats récentes : rien de nouveau ({', '.join(vus)})")
        return ms
    add = prepare(neufs, tour)
    for m in add:
        m["mn"] += 200000
    avec = sum(1 for m in add if m["wst"] or m["lst"])
    ms = sorted(ms + add, key=lambda m: (m["ts"], m["ro"], m["mn"]))
    diag.append(f"{tour} : +{len(add)} matchs récents avec stats (dont {avec} avec service), du {add[0]['ts']} au {add[-1]['ts']} [{', '.join(vus)}] ; {len(inconnus)} joueurs hors base")
    return ms


def rang_tour(rd):
    r = (rd or "").lower()
    for k, v in (("final", 7), ("semi", 6), ("quarter", 5), ("16", 4), ("32", 3), ("64", 2), ("128", 1)):
        if k in r and not (k == "final" and ("semi" in r or "quarter" in r)):
            return v
    return 3


def completer(tour, ms):
    """Ajoute les matchs terminés vus sur ESPN depuis la fin de la base Sackmann (sans stats de service)."""
    base_last = max((m["ts"] for m in ms if not m.get("x")), default=ms[-1]["ts"])
    hier = MAINT.date() - dt.timedelta(days=1)
    debut = dt.datetime.strptime(base_last, "%Y%m%d").date()
    debut = max(debut, hier - dt.timedelta(days=260))
    if debut > hier:
        return ms
    try:
        cache = json.load(open(EXTRA)).get(tour, {})
    except Exception:
        cache = {}
    recs = cache.get("matchs", [])
    vus = {(r["i"], tuple(r["n"])) for r in recs}
    jusque = cache.get("jusque")
    d = debut
    if jusque:
        d = max(d, dt.datetime.strptime(jusque, "%Y%m%d").date() + dt.timedelta(days=1))
    echecs, dernier_ok, n_jours = 0, (jusque and dt.datetime.strptime(jusque, "%Y%m%d").date()) or debut - dt.timedelta(days=1), 0
    while d <= hier:
        try:
            prog = espn(tour, d)
            echecs = 0
        except Exception as e:
            echecs += 1
            if echecs >= 5:
                erreurs.append(f"ESPN {tour} rattrapage interrompu au {d} : {e}")
                break
            d += dt.timedelta(days=1)
            continue
        if echecs == 0 and dernier_ok == d - dt.timedelta(days=1):
            dernier_ok = d
        n_jours += 1
        for c in prog:
            if c["etat"] != "post" or c["gagnant"] is None or not c["score"]:
                continue
            k = (c["id"], tuple(c["noms"]))
            if k in vus:
                continue
            vus.add(k)
            recs.append(dict(i=c["id"], n=c["noms"], tn=c["tn"], rd=c["rd"], sc=c["score"], g=c["gagnant"],
                             d=(c["t"] or f"{d:%Y-%m-%d}")[:10].replace("-", "")))
        d += dt.timedelta(days=1)
    try:
        json.dump({**(json.load(open(EXTRA)) if __import__("os").path.exists(EXTRA) else {}),
                   tour: {"jusque": f"{dernier_ok:%Y%m%d}", "matchs": recs}}, open(EXTRA, "w"), ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        erreurs.append(f"{EXTRA} : {e}")
    if not recs:
        return ms
    P, info, H, names = par_joueur(ms)
    trouve = trouveur(P, names)
    T = {}
    for m in ms:
        if not m.get("x"):
            T[norm(m["tn"])] = (m["surf"], m["lv"])
    paires = {frozenset((m["wid"], m["lid"])) for m in ms if m["ts"] == base_last and not m.get("x")}
    ajoutes = []
    for n_, r in enumerate(sorted(recs, key=lambda x: x["d"])):
        if r["d"] < base_last:
            continue
        ids = []
        for nm in r["n"]:
            pid = trouve(nm)
            ids.append(pid or tour + "X" + norm(nm)[:40])
        g = r["g"]
        w, l = (ids[0], ids[1]) if g == 0 else (ids[1], ids[0])
        if frozenset((w, l)) in paires:
            continue
        wn, ln_ = (r["n"][0], r["n"][1]) if g == 0 else (r["n"][1], r["n"][0])
        tnorm = norm(r["tn"])
        best = None
        for k, v in T.items():
            if k and (k in tnorm or tnorm in k) and (best is None or len(k) > len(best[0])):
                best = (k, v)
        surf, lv = best[1] if best else ("hard", "")
        sc = r["sc"] if g == 0 else flip(r["sc"])
        iw, il = info.get(w, {}), info.get(l, {})
        ajoutes.append(dict(
            ts=r["d"], mn=100000 + n_, ro=rang_tour(r["rd"]), rd=r["rd"], tn=r["tn"], lv=lv, surf=surf,
            bo=5 if (tour == "atp" and lv == "G") else 3, sc=sc, ret=False, wid=w, lid=l, wn=wn, ln=ln_,
            wrk=iw.get("rk"), lrk=il.get("rk"), wioc=iw.get("ioc", ""), lioc=il.get("ioc", ""),
            wh=iw.get("h", ""), lh=il.get("h", ""), wht=iw.get("ht"), lht=il.get("ht"),
            wag=iw.get("ag"), lag=il.get("ag"), wst=None, lst=None, ec=1))
    if ajoutes:
        ms = sorted(ms + ajoutes, key=lambda m: (m["ts"], m["ro"], m["mn"]))
        diag.append(f"{tour} : +{len(ajoutes)} matchs récents depuis ESPN (du {ajoutes[0]['ts']} au {ajoutes[-1]['ts']}), sans stats de service")
    return ms


def main():
    tours = {}
    for tour in ("atp", "wta"):
        try:
            rows = charge(tour)
        except Exception as e:
            erreurs.append(f"{tour} : {e}")
            rows = []
        ms = prepare(rows, tour)
        if not ms:
            diag.append(f"{tour} : aucune donnée Sackmann")
            continue
        try:
            ms = tml(tour, ms)
        except Exception as e:
            erreurs.append(f"{tour} : stats récentes : {e}")
        try:
            ms = completer(tour, ms)
        except Exception as e:
            erreurs.append(f"{tour} : rattrapage ESPN : {e}")
        E, ES, CS = elos(ms)
        P, info, H, names = par_joueur(ms)
        cut52 = (MAINT.date() - dt.timedelta(days=364)).strftime("%Y%m%d")
        cut3y = (MAINT.date() - dt.timedelta(days=3 * 365)).strftime("%Y%m%d")
        prepare_base(P, (MAINT.date() - dt.timedelta(days=730)).strftime("%Y%m%d"))
        D = distribs(P, cut52)
        diag.append(f"{tour} : notes corrigées du niveau des adversaires ({len(BASE)} joueurs de référence)")
        idx, derniers, idx2 = {}, {}, {}
        for pid, R in P.items():
            if R[-1]["d"] >= (MAINT.date() - dt.timedelta(days=900)).strftime("%Y%m%d"):
                for k in (norm(names[pid]),):
                    if k not in idx or R[-1]["d"] >= derniers.get(k, ""):
                        idx[k], derniers[k] = pid, R[-1]["d"]
                idx2.setdefault(tkn(names[pid]), []).append(pid)
        init = defaultdict(list)
        for pid, R in P.items():
            if R[-1]["d"] >= (MAINT.date() - dt.timedelta(days=900)).strftime("%Y%m%d"):
                parts = names[pid].split()
                if len(parts) >= 2:
                    init[norm(parts[-1]) + norm(parts[0])[:1]].append(pid)
        T = {}
        for m in ms:
            if not m.get("x"):
                T[norm(m["tn"])] = (m["surf"], m["lv"], m["ts"], m["tn"])
        aces_conc = []
        for pid, R in P.items():
            for r in R:
                if r["d"] >= cut52 and r["st"] and r["ost"] and not r["x"]:
                    aces_conc.append(r["ost"]["ace"] / (r["bo"] / 3.0))
        ST = styles(P, (MAINT.date() - dt.timedelta(days=3 * 365)).strftime("%Y%m%d"))
        cnt = defaultdict(int)
        for v in ST.values():
            cnt[v["s"]] += 1
        diag.append(f"{tour} : styles de jeu : {len(ST)} joueurs classés (" + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items(), key=lambda x: -x[1])) + ")")
        tours[tour] = dict(BASE=dict(BASE), MC=dict(MC), ST=ST, idx2=idx2, ms=ms, E=E, ES=ES, CS=CS, P=P, info=info, H=H, names=names, D=D, idx=idx, init=init, T=T,
                           cut52=cut52, cut3y=cut3y, ace_moy=sum(aces_conc) / len(aces_conc) if aces_conc else None,
                           dern=ms[-1]["ts"])
        diag.append(f"{tour} : {len(ms)} matchs chargés, {len(P)} joueurs, dernier tournoi débuté le {ms[-1]['ts']}")

    jours = [MAINT.date() + dt.timedelta(days=k) for k in range(-1, 7)]
    matchs, joueurs, cache_met = [], {}, {}
    for tour, Z in tours.items():
        BASE.clear(), MC.clear()
        BASE.update(Z["BASE"]), MC.update(Z["MC"])
        vus = set()
        for jour in jours:
            try:
                prog = espn(tour, jour)
            except Exception as e:
                erreurs.append(f"ESPN {tour} {jour} : {e}")
                continue
            for c in prog:
                cle = (c["id"], tuple(c["noms"]))
                if cle in vus:
                    continue
                vus.add(cle)
                tnorm = norm(c["tn"])
                best = None
                for k, v in Z["T"].items():
                    if k and (k in tnorm or tnorm in k) and (best is None or len(k) > len(best[0])
                                                              or (len(k) == len(best[0]) and v[2] > best[1][2])):
                        best = (k, v)
                surf, lv, tkey = ("hard", "", "")
                if best:
                    surf, lv, tkey = best[1][0], best[1][1], best[0]
                pids = []
                for nm in c["noms"]:
                    pid = Z["idx"].get(norm(nm))
                    if pid is None and len(Z["idx2"].get(tkn(nm), [])) == 1:
                        pid = Z["idx2"][tkn(nm)][0]
                    if pid is None:
                        parts = nm.split()
                        cand = Z["init"].get(norm(parts[-1]) + norm(parts[0])[:1], []) if len(parts) >= 2 else []
                        pid = cand[0] if len(cand) == 1 else None
                    pids.append(pid)
                if c.get("amb") and not all(pids):
                    continue
                bo = 5 if (tour == "atp" and lv == "G") else 3
                m = dict(i=f"{tour}-{c['id'] or len(matchs)}", tour=tour, tn=c["tn"], lv=lv, surf=surf, t=c["t"], rd=c["rd"],
                         s=c["etat"], sc=c["score"], g=c["gagnant"], nm=c["noms"],
                         p=[(tour + ":" + x[len(tour):]) if x else None for x in pids], bo=bo, cl=tkey)
                coords = COORD.get(tkey)
                if coords and c["t"] and c["etat"] == "pre":
                    ck = (coords, c["t"][:13])
                    if ck not in cache_met:
                        cache_met[ck] = meteo(coords[0], coords[1], c["t"])
                    m["me"] = cache_met[ck]
                if all(pids):
                    a, b = pids
                    for pid in (a, b):
                        key = tour + ":" + pid[len(tour):] + "|" + surf + "|" + tkey
                        if key not in joueurs:
                            joueurs[key] = fiche(pid, Z["P"], Z["info"], Z["E"], Z["ES"], Z["CS"], surf, Z["cut52"],
                                                 Z["cut3y"], tkey, Z["D"], Z["ace_moy"])
                    fa, fb = joueurs[tour + ":" + a[len(tour):] + "|" + surf + "|" + tkey], joueurs[tour + ":" + b[len(tour):] + "|" + surf + "|" + tkey]
                    diff = 0.55 * (fa["es"] - fb["es"]) + 0.45 * (fa["ea"] - fb["ea"])
                    m["pr"] = round(1 / (1 + 10 ** (-diff / 400)), 3)
                    m["k"] = [tour + ":" + a[len(tour):] + "|" + surf + "|" + tkey, tour + ":" + b[len(tour):] + "|" + surf + "|" + tkey]
                    hh = Z["H"].get(tuple(sorted((a, b))), [])
                    m["h2h"] = [[x["ts"], x["tn"], x["surf"], x["rd"], 1 if x["wid"] == a else 0,
                                 x["sc"] if x["wid"] == a else flip(x["sc"]), x["lv"]] for x in hh[::-1]]
                    sa, sb = Z["ST"].get(a), Z["ST"].get(b)
                    if sa and sb:
                        m["sty"] = [sa, sb]
                        m["vs"] = [perf_style(a, sb["s"], Z["P"], Z["ST"], surf, Z["cut3y"]),
                                   perf_style(b, sa["s"], Z["P"], Z["ST"], surf, Z["cut3y"])]
                    am = Z["ace_moy"]
                    mm = []
                    for x, y in ((fa, fb), (fb, fa)):
                        if x["acr"] is None:
                            mm.append(None)
                            continue
                        fac = 1.0
                        if am and y["acc"]:
                            fac = max(0.6, min(1.6, y["acc"] / am))
                        mean = x["acr"] * fac * bo / 3.0
                        v = max(mean, (x["acv"] or 0) * (mean / x["acr"]) ** 2 if x["acr"] else mean)
                        mm.append([round(mean, 2), round(v, 2)])
                    m["ac"] = mm
                elif any(pids):
                    ks = []
                    for pid in pids:
                        if pid is None:
                            ks.append(None)
                            continue
                        key = tour + ":" + pid[len(tour):] + "|" + surf + "|" + tkey
                        if key not in joueurs:
                            joueurs[key] = fiche(pid, Z["P"], Z["info"], Z["E"], Z["ES"], Z["CS"], surf, Z["cut52"],
                                                 Z["cut3y"], tkey, Z["D"], Z["ace_moy"])
                        ks.append(key)
                    m["k"] = ks
                matchs.append(m)
        diag.append(f"ESPN {tour} : {len([x for x in matchs if x['tour'] == tour])} matchs de simple")

    diag.append("ESPN cotes (exemple) : " + (ODDS_EX[0] if ODDS_EX else "aucune cote dans les données ESPN"))
    diag.append(f"ESPN : {len(VUS)} événements différents vus")
    diag.append("ESPN coupes/équipes vues : " + (" | ".join(sorted(VUS2)[:12]) or "aucune"))
    inconnus = sorted({n for m in matchs for n, p in zip(m["nm"], m["p"]) if p is None})
    if inconnus:
        diag.append("joueurs non reconnus : " + ", ".join(inconnus[:12]) + ("…" if len(inconnus) > 12 else ""))
    matchs.sort(key=lambda m: m["t"])
    out = {"maj": MAINT.strftime("%Y-%m-%d %H:%M UTC"), "source": "Jeff Sackmann (CC BY-NC-SA 4.0), ESPN, Open-Meteo",
           "arret": {t: Z["dern"] for t, Z in tours.items() if Z["dern"] < (MAINT.date() - dt.timedelta(days=6)).strftime("%Y%m%d")}, "diag": diag, "erreurs": erreurs, "matchs": matchs, "joueurs": joueurs}
    with open("tennis.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("\n".join(diag + erreurs))
    print(f"tennis.json : {len(matchs)} matchs, {len(joueurs)} fiches")


if __name__ == "__main__":
    main()
