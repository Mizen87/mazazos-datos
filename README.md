# mazazos-datos

Qué se juega en cada formato, en una lista pequeña: en cuántos mazos de torneo sale cada carta, con cuántas copias, y los arquetipos (grupos de mazos parecidos). La usa la app [Mazazos](https://www.jucabime.com) para sus consejos y se rehace sola dos veces por semana.

**What is this?** Aggregated play rates per constructed format (share of tournament decks playing each card, average copies, and clusters of similar decks), rebuilt automatically twice a week. No players, no full decklists.

- `formatos-1.txt`: la lista. El formato está explicado al principio de `genera.py`.
- Con torneos propios: Standard, Pioneer, Modern, Legacy, Vintage, Pauper, Premodern y Duel Commander. De los demás no se publican torneos y salen de sus vecinos, solo con lo que es legal en ellos (la línea `F` dice de cuáles): Historic (los mazos de Pioneer y Modern que se pueden jugar en él), Timeless (Modern y Legacy), Brawl y Gladiator (Duel Commander), Standard Brawl (Standard), Old School y Penny Dreadful (cartas sueltas de los formatos parecidos).
- `genera.py`: el programa que la hace. `comprueba.py`: lo que se mira antes de publicarla.

## De dónde sale / Sources

- Torneos / tournament results: [MTG_decklistcache](https://github.com/fbettega/MTG_decklistcache), de fbettega (GPL-3.0). ¡Gracias! / Thank you!
- Datos de cartas / card data: [Scryfall](https://scryfall.com) (bulk data).

## Licencia / License

GPL-3.0, como el archivo de torneos del que sale. / GPL-3.0, like the tournament archive it is built from.

Unofficial Fan Content permitted under the Fan Content Policy. Not approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the Coast. ©Wizards of the Coast LLC.
