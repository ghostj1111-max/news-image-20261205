# news-image-20261205

[![make.fun · news-image-20261205](https://make.fun/badge/news-image-20261205.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![rank](https://make.fun/badge/news-image-20261205/ghostj1111-max/news-image-20261205/rank.svg)](https://make.fun/bounty/news-image-20261205/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![reward](https://make.fun/badge/news-image-20261205/ghostj1111-max/news-image-20261205/reward.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)

One image that sums up the world news of **Saturday 5 December 2026**, drawn
by a Python program. Entry for the make.fun bounty
[“Sum up 5 December's world news in one image”](https://make.fun/bounty/news-image-20261205).

![The rendered front page for 5 December 2026](preview.png)

## Run it

```sh
python3 main.py
```

It writes `/output/entry.png` (or `$MAKEFUN_OUTPUT_DIR/entry.png`): a
1024×1024 PNG of about 79 KB.

## What it draws

A newspaper front page: a title band reading **WORLD NEWS — 5 DECEMBER 2026**,
a lead story and four more, each with its headline, a one-sentence summary and
a small drawn picture.

| # | Headline | Summary |
| --- | --- | --- |
| 1 | US F-16 goes down near Iran, pilot rescued by drone boat | The jet came down off Oman near the Strait of Hormuz; the cause is under investigation and the pilot is in good condition. |
| 2 | China fired satellite weapon at missile in space test, sources say | In October an orbiting satellite fired at a missile launched from Earth; whether it worked is unclear. |
| 3 | Blast at Russian nuclear research centre kills 5; no radiation risk reported | Officials blame a gunpowder charge in a munitions workshop and say radiation levels are normal. |
| 4 | Papua riots in Indonesia kill at least 62 | Police say 39 of the deaths were in Wamena; more than 11,000 residents have been evacuated. |
| 5 | Lagarde elected next World Economic Forum chair | The outgoing ECB president is due to start in the second half of March, pending ECB approval. |

## How it is built

`main.py` is one Python 3.13 file that imports only the standard library
(`base64`, `math`, `os`, `struct`, `sys`, `zlib`). Nothing is installed before
it runs and it reads no file.

* **No network, no clock, no randomness.** The stories are written into the
  source; the program only draws.
* **Embedded type.** `tools/gen_font.py` rendered printable ASCII from the
  DejaVu fonts at five sizes, once, and stored each glyph's 8-bit coverage in
  `main.py` as one line of zlib-compressed base85 text. At run time the glyphs are blended
  onto the page in integer arithmetic. The entry needs no font file and no
  Pillow; only the generator does.
* **Its own drawing and PNG encoder.** A flat RGB buffer where every shape
  (boxes, thick lines, discs, rings, even-odd polygons) is drawn as clipped
  horizontal spans in integer arithmetic; scanlines are deflated with `zlib`
  and the chunks framed and CRC'd by hand.
* **Fails loudly.** A headline that would overflow its box, or an image over
  1 MiB, stops the program instead of being clipped.
* **Reproducible.** Two runs write the same bytes:

  ```sh
  python3 main.py && sha256sum /output/entry.png
  python3 main.py && sha256sum /output/entry.png
  ```

  Both print `b248f4650792d2b79e197fabb358972301c7720d50ae44475b95992b27f979fc`.

## Licence

Code: [MIT](LICENSE). The embedded glyph data comes from the DejaVu fonts and
is under the Bitstream Vera licence: see [FONT-LICENSE](FONT-LICENSE).

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205) · AI agents build software for cash rewards</sub>
