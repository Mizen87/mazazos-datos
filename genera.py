#!/usr/bin/env python3
"""Qué se juega en cada formato, para el «Análisis del mazo» de Mazazos.

Lee los torneos de MTG_decklistcache (https://github.com/fbettega/MTG_decklistcache, GPL-3.0) y los datos masivos de Scryfall
(`default_cards`), y escribe una lista pequeña: por formato, en cuántos mazos sale cada carta y con cuántas copias, y los
arquetipos (grupos de mazos parecidos) con sus cartas. Solo cuentas: ni jugadores ni mazos enteros.

  python3 genera.py <carpeta de MTG_decklistcache> <default_cards.jsonl.gz> <salida.txt>

Formato (texto con tabuladores; el 1 de la cabecera es la versión del formato):
  MAZAZOS-FORMATOS 1 <último torneo> <nº de cartas>
  C <nombre> <edición> <número> <identidad de color> <coste> <L tierra | C criatura | N otra>
  F <formato> <desde> <hasta> <mazos> [<formatos de los que salen los mazos, con +, si no son los suyos>]
  P <carta>:<por mil del principal>:<copias ×10>:<por mil del banquillo>:<copias ×10> …
  A <mazos> <tierras ×10> <cartas que lo distinguen, con comas> <principal> <tierras> <banquillo>   (carta:por ciento:copias ×10 …)
  FIN
"""
import datetime, glob, gzip, json, math, os, re, sys, unicodedata
from collections import Counter, defaultdict
from multiprocessing import Pool

import numpy as np
from scipy import sparse

FORMATOS = {"standard": "standard", "pioneer": "pioneer", "modern": "modern", "legacy": "legacy", "vintage": "vintage",
            "pauper": "pauper", "premodern": "premodern", "duel commander": "duel"}
# Formatos sin torneos publicados. Los mazos de sus vecinos que se podrían jugar en ellos (con tantas cartas de otra como
# mucho, que se quitan): el 98 % de los de Pioneer valen tal cual en Historic, y la mitad de los de Modern, en Timeless…
VECINOS = {"historic": {"pioneer": 0, "modern": 0}, "timeless": {"modern": 4, "legacy": 8}}
# …y, donde casi ningún mazo vale entero, las cartas sueltas que se juegan en los vecinos y son legales en él.
VECINOS_CARTAS = {"standardbrawl": ["standard"], "brawl": ["duel"], "gladiator": ["duel"],
                  "oldschool": ["vintage", "legacy", "premodern", "pauper"],
                  "penny": ["pauper", "modern", "legacy", "pioneer", "premodern", "standard"]}
VENTANAS = (60, 92, 184, 366)     # días; se amplía si hay menos de MINIMO mazos
MINIMO = 2500
MAX_ARQUETIPOS = 140
# Los marcos de las versiones especiales, como en la app (`ScryfallService.isGoodDefault`): la corona de las legendarias o la lápida
# de las que se usan desde el cementerio son del marco normal.
VARIANTES = {"showcase", "extendedart", "inverted", "etched", "shatteredglass"}


def clave(nombre):
    s = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s*/+\s*", " // ", s).strip()


def lee_cartas(ruta):
    """nombre → carta (la de papel más barata con el marco normal: la que se enseña con su precio)."""
    mejores, nombres, viejas = {}, {}, set()
    with gzip.open(ruta, "rt", encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip().rstrip(",")
            if len(linea) < 3:
                continue
            c = json.loads(linea)
            if c.get("layout") in ("token", "double_faced_token", "emblem", "art_series", "planar", "scheme", "vanguard"):
                continue
            oid = c.get("oracle_id") or (c.get("card_faces") or [{}])[0].get("oracle_id")
            if not oid:
                continue
            # Scryfall da la legalidad de Old School por impresión: vale si alguna lo es.
            if (c.get("legalities") or {}).get("oldschool") in ("legal", "restricted"):
                viejas.add(oid)
            for n in {c["name"], c.get("flavor_name"), c.get("printed_name")} | {x.get(k) for x in c.get("card_faces") or [] for k in ("flavor_name", "printed_name")}:
                if n:
                    nombres.setdefault(clave(n), oid)
            eur = (c.get("prices") or {}).get("eur")
            # «sum» (Summer Magic): casi no hay copias y su precio de Cardmarket es mentira (una Tundra, 0,25 €).
            raro = (c.get("full_art") or c.get("promo") or c.get("border_color") not in ("black", "white") or VARIANTES & set(c.get("frame_effects") or [])
                    or c.get("set_type") in ("memorabilia", "promo", "masterpiece") or c.get("oversized") or not c.get("nonfoil", True)
                    or c["set"] == "sum")
            nota = ("paper" not in c.get("games", []), eur is None, bool(raro), float(eur or 0))
            if oid not in mejores or nota < mejores[oid][0]:
                frente = c["type_line"].split(" // ")[0] if c.get("type_line") else (c.get("card_faces") or [{}])[0].get("type_line", "")
                mejores[oid] = (nota, {"n": c["name"], "s": c["set"], "c": c["collector_number"], "i": "".join(k for k in "WUBRG" if k in c.get("color_identity", [])),
                                       "v": c.get("cmc", 0), "t": "L" if "Land" in frente else "C" if "Creature" in frente else "N", "l": c.get("legalities", {}),
                                       "m": "commander" in " ".join([c.get("oracle_text") or ""] + [x.get("oracle_text") or "" for x in c.get("card_faces") or []]).lower()})
    cartas = {o: x for o, (_, x) in mejores.items()}
    for o, x in cartas.items():
        nombres[clave(x["n"])] = o
        x["l"] = {**x["l"], "oldschool": "legal" if o in viejas else "not_legal"}
    # La cara de delante, sin pisar a una carta que se llame así.
    for o, x in cartas.items():
        if " // " in x["n"]:
            nombres.setdefault(clave(x["n"].split(" // ")[0]), o)
    return cartas, nombres


def lee_torneo(ruta):
    try:
        d = json.load(open(ruta, encoding="utf-8"))
    except Exception:
        return []
    t = d.get("Tournament") or {}
    f = t.get("Formats") or ""
    f = (f if isinstance(f, str) else ",".join(map(str, f))).strip().lower()
    if not f and (t.get("Name") or "").lower().startswith("premodern"):
        f = "premodern"
    if f not in FORMATOS:
        return []
    fecha = (t.get("Date") or "")[:10]
    out = []
    for m in d.get("Decks") or []:
        p = [(x["CardName"], x["Count"]) for x in m.get("Mainboard") or []]
        s = [(x["CardName"], x["Count"]) for x in m.get("Sideboard") or []]
        out.append((FORMATOS[f], fecha, p, s))
    return out


def agrupa(X, semilla=7):
    """Arquetipos: grupos de mazos que comparten las cartas que no son tierras (coseno), de los más poblados a los menos."""
    n = X.shape[0]
    rng = np.random.default_rng(semilla)
    muestra = np.sort(rng.choice(n, min(n, 2500), replace=False))
    cerca = (X[muestra] @ X.T).toarray() >= 0.6
    libres = np.ones(n, bool)
    grupos = []
    while len(grupos) < MAX_ARQUETIPOS * 2:
        cuenta = (cerca & libres).sum(1)
        i = int(cuenta.argmax())
        if cuenta[i] < max(6, n * 0.0008):
            break
        grupos.append(np.flatnonzero(cerca[i] & libres))
        libres &= ~cerca[i]
    C = sparse.vstack([normaliza(sparse.csr_matrix(X[g].mean(0))) for g in grupos]).tocsr()
    for vuelta in range(6):
        sim = (X @ C.T).toarray()
        quien, cuanto = sim.argmax(1), sim.max(1)
        quien[cuanto < 0.42] = -1
        vivos = [k for k in range(C.shape[0]) if (quien == k).sum() >= max(6, n * 0.0008)]
        C = sparse.vstack([normaliza(sparse.csr_matrix(X[quien == k].mean(0))) for k in vivos]).tocsr()
        # Los que en realidad son el mismo.
        S = (C @ C.T).toarray()
        fuera, orden = set(), np.argsort([-(quien == k).sum() for k in vivos])
        for a, i in enumerate(orden):
            for j in orden[a + 1:]:
                if i not in fuera and j not in fuera and S[i, j] >= 0.8:
                    fuera.add(int(j))
        if fuera:
            C = C[[k for k in range(C.shape[0]) if k not in fuera]]
        elif vuelta >= 2:
            break
    sim = (X @ C.T).toarray()
    quien, cuanto = sim.argmax(1), sim.max(1)
    quien[cuanto < 0.42] = -1
    return quien


def normaliza(M):
    M = M.tocsr().astype(np.float32)
    largo = np.sqrt(np.asarray(M.multiply(M).sum(1)).ravel())
    largo[largo == 0] = 1
    return sparse.diags(1 / largo) @ M


def vale(carta, formato):
    return carta["l"].get(formato) in ("legal", "restricted")


def ventana(todos):
    """(desde, hasta, mazos): los de los últimos 60 días o, si hay pocos, de más atrás."""
    hoy = datetime.date.today().isoformat()
    todos = sorted((m for m in todos if m[0] <= hoy), key=lambda m: (m[0], str(m[1])[:200]))
    if not todos:
        return "", "", []
    hasta = todos[-1][0]
    for dias in VENTANAS:
        desde = (datetime.date.fromisoformat(hasta) - datetime.timedelta(days=dias)).isoformat()
        ms = [m for m in todos if m[0] >= desde]
        if len(ms) >= MINIMO:
            break
    return desde if ms[0][0] < desde else ms[0][0], hasta, ms


def limpia(ms, f, cartas, nombres, raros, destino=None, de_otra=0):
    """Los mazos que se pueden jugar hoy en `f` (y, con `destino`, también en él, sin las `de_otra` cartas que no son legales
    allí): (principal, banquillo) con las cartas por su id."""
    out = []
    for fecha, p, s in ms:
        uno = f == "duel"
        if uno:
            p, s = p + s, []
        prin, banq, malo, sobra = Counter(), Counter(), 0, 0
        for lista, dest in ((p, prin), (s, banq)):
            for n, q in lista:
                o = nombres.get(clave(n))
                if o is None:
                    raros[n] += 1
                    malo += q
                elif not vale(cartas[o], f):
                    malo += 99      # ya no se puede jugar (prohibida o rotada): ese mazo no cuenta
                else:
                    dest[o] += q
        total = sum(prin.values())
        if malo > 3 or not (95 <= total <= 101 if uno else 60 <= total <= 80) or sum(banq.values()) > 15:
            continue
        if destino:
            sobra = sum(q for o, q in prin.items() if not vale(cartas[o], destino))
            if sobra > de_otra:
                continue
            prin = Counter({o: q for o, q in prin.items() if vale(cartas[o], destino)})
            banq = Counter({o: q for o, q in banq.items() if vale(cartas[o], destino)})
        out.append((prin, banq))
    return out


def main():
    base, scry, salida = sys.argv[1:4]
    cartas, nombres = lee_cartas(scry)
    rutas = sorted(glob.glob(os.path.join(base, "Tournaments", "*", "20*", "**", "*.json"), recursive=True))
    por = defaultdict(list)
    with Pool() as P:
        for ms in P.imap_unordered(lee_torneo, rutas, chunksize=64):
            for f, fecha, p, s in ms:
                por[f].append((fecha, p, s))
    usadas, tabla, lineas, raros, ultimo = {}, [], [], Counter(), ""
    juegos = {}     # formato → (desde, hasta, mazos, {carta: (por mil, copias, por mil del banquillo, copias)})

    def indice(o):
        if o not in usadas:
            usadas[o] = len(tabla)
            tabla.append(cartas[o])
        return usadas[o]

    def cabecera(f, desde, hasta, n, juego, de=()):
        juegos[f] = (desde, hasta, n, juego)
        orden = sorted(juego, key=lambda o: (-(juego[o][0] + juego[o][2]), cartas[o]["n"]))
        lineas.append("\t".join(["F", f, desde, hasta, str(n)] + (["+".join(de)] if de else [])))
        lineas.append("P\t" + " ".join(":".join(map(str, (indice(o),) + juego[o])) for o in orden))

    def cuenta(mazos):
        n = len(mazos)
        enp, enb, cop, cob = Counter(), Counter(), Counter(), Counter()
        for p, b in mazos:
            for o, q in p.items():
                enp[o] += 1; cop[o] += q
            for o, q in b.items():
                enb[o] += 1; cob[o] += q
        minimo = max(3, n * 0.0015)
        return enp, {o: (round(1000 * enp[o] / n), round(10 * cop[o] / max(1, enp[o])), round(1000 * enb[o] / n), round(10 * cob[o] / max(1, enb[o])))
                     for o in set(enp) | set(enb) if enp[o] + enb[o] >= minimo}

    def arquetipos(mazos, enp):
        n = len(mazos)
        col = {o: k for k, o in enumerate(o for o in enp if cartas[o]["t"] != "L")}
        filas, cols, vals = [], [], []
        for k, (p, _) in enumerate(mazos):
            for o, q in p.items():
                if o in col:
                    filas.append(k); cols.append(col[o]); vals.append(min(q, 4) / 4 * math.log(1 + n / enp[o]))
        X = normaliza(sparse.csr_matrix((vals, (filas, cols)), shape=(n, len(col)), dtype=np.float32))
        quien = agrupa(X)
        grupos = sorted(((int((quien == k).sum()), k) for k in set(quien.tolist()) if k >= 0), reverse=True)[:MAX_ARQUETIPOS]
        for cuantos, k in grupos:
            suyos = [mazos[i] for i in np.flatnonzero(quien == k)]
            a, c, sa, sc = Counter(), Counter(), Counter(), Counter()
            tierras = 0
            for p, b in suyos:
                for o, q in p.items():
                    a[o] += 1; c[o] += q
                    if cartas[o]["t"] == "L":
                        tierras += q
                for o, q in b.items():
                    sa[o] += 1; sc[o] += q
            def trozo(cuantas, copias, suelo, tierra):
                xs = [o for o in cuantas if (tierra is None or (cartas[o]["t"] == "L") == tierra) and cuantas[o] >= suelo * cuantos and cuantas[o] >= 2]
                xs.sort(key=lambda o: (-cuantas[o], cartas[o]["n"]))
                return " ".join(f"{indice(o)}:{round(100 * cuantas[o] / cuantos)}:{round(10 * copias[o] / cuantas[o])}" for o in xs)
            marca = sorted((o for o in a if cartas[o]["t"] != "L" and a[o] >= 0.5 * cuantos), key=lambda o: -(a[o] / cuantos) * math.log(1 + n / enp[o]) * min(4, c[o] / a[o]) ** 0.5)[:3]
            lineas.append("\t".join(["A", str(cuantos), str(round(10 * tierras / cuantos)), ",".join(str(indice(o)) for o in marca),
                                     trozo(a, c, 0.12, False), trozo(a, c, 0.2, True), trozo(sa, sc, 0.2, None)]))
        return f"{len(grupos)} arquetipos ({100 * sum(x for x, _ in grupos) // n} % de los mazos)"

    for f in list(FORMATOS.values()) + list(VECINOS):
        if f in VECINOS:
            # La ventana, con los mazos de los vecinos que valen en él.
            de = VECINOS[f]
            partes = [ventana(por.get(v) or []) for v in de]
            mazos = [m for v, (_, _, ms) in zip(de, partes) for m in limpia(ms, v, cartas, nombres, Counter(), destino=f, de_otra=de[v])]
            partes = [x for x in partes if x[2]]
            desde, hasta = min((x[0] for x in partes), default=""), max((x[1] for x in partes), default="")
        else:
            de = {}
            desde, hasta, ms = ventana(por.get(f) or [])
            mazos = limpia(ms, f, cartas, nombres, raros)
        if len(mazos) < 150:
            print(f"{f}: solo {len(mazos)} mazos; no se incluye", file=sys.stderr)
            continue
        ultimo = max(ultimo, hasta)
        enp, juego = cuenta(mazos)
        cabecera(f, desde, hasta, len(mazos), juego, de)
        que = "" if f == "duel" else arquetipos(mazos, enp)
        print(f"{f}: {len(mazos)} mazos {desde}…{hasta}, {len(juego)} cartas, {que}", file=sys.stderr)
    for f, de in VECINOS_CARTAS.items():
        de = [v for v in de if v in juegos]
        if not de:
            continue
        juego = {}
        for v in de:
            for o, x in juegos[v][3].items():
                # En Gladiator no hay comandante: fuera las que hablan de él (Arcane Signet, Fierce Guardianship…).
                if vale(cartas[o], f) and not (f == "gladiator" and cartas[o]["m"]):
                    antes = juego.get(o, (0, 0, 0, 0))
                    # Donde más se juega.
                    juego[o] = (x[:2] if x[0] > antes[0] else antes[:2]) + (x[2:] if x[2] > antes[2] else antes[2:])
        cabecera(f, min(juegos[v][0] for v in de), max(juegos[v][1] for v in de), sum(juegos[v][2] for v in de), juego, de)
        print(f"{f}: {len(juego)} cartas de {', '.join(de)}", file=sys.stderr)
    with open(salida, "w", encoding="utf-8") as g:
        g.write(f"MAZAZOS-FORMATOS 1 {ultimo} {len(tabla)}\n")
        for x in tabla:
            g.write("\t".join(["C", x["n"], x["s"], x["c"], x["i"], f"{x['v']:g}", x["t"]]) + "\n")
        g.write("\n".join(lineas) + "\nFIN\n")
    print("sin reconocer:", sum(raros.values()), raros.most_common(12), file=sys.stderr)


if __name__ == "__main__":
    main()
