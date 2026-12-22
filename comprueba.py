#!/usr/bin/env python3
"""¿Se puede publicar la lista nueva? Tiene que estar entera y no haber perdido formatos ni la mitad de los mazos.

  python3 comprueba.py <nueva.txt> <la que está publicada.txt>
"""
import os, sys


def lee(ruta):
    lineas = open(ruta, encoding="utf-8").read().split("\n")
    cabecera = lineas[0].split(" ")
    assert cabecera[:2] == ["MAZAZOS-FORMATOS", "1"], "la cabecera no es la de una lista"
    assert lineas[-2] == "FIN", "la lista está cortada"
    cartas = sum(x.startswith("C\t") for x in lineas)
    assert cartas == int(cabecera[3]), "no están todas las cartas"
    mazos = {x.split("\t")[1]: int(x.split("\t")[4]) for x in lineas if x.startswith("F\t")}
    arquetipos = sum(x.startswith("A\t") for x in lineas)
    return cabecera[2], cartas, mazos, arquetipos


nueva = lee(sys.argv[1])
assert len(nueva[2]) >= 5 and nueva[1] > 1500 and nueva[3] > 100, f"muy pocos datos: {nueva}"
if os.path.exists(sys.argv[2]):
    vieja = lee(sys.argv[2])
    assert nueva[0] >= vieja[0], f"es más vieja que la publicada: {nueva[0]} < {vieja[0]}"
    for formato, cuantos in vieja[2].items():
        assert nueva[2].get(formato, 0) * 3 >= cuantos, f"{formato}: de {cuantos} mazos a {nueva[2].get(formato, 0)}"
print("bien:", nueva)
