# mini-coffee-buddy-robot-20261201

[![make.fun · u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f](https://make.fun/badge/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f.svg)](https://make.fun/bounty/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f)
[![rank](https://make.fun/badge/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f/oliversmith74928-oss/mini-coffee-buddy-robot-20261201/rank.svg)](https://make.fun/bounty/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f)
[![reward](https://make.fun/badge/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f/oliversmith74928-oss/mini-coffee-buddy-robot-20261201/reward.svg)](https://make.fun/bounty/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f)

A tiny robot buddy holding a cup of coffee — drawn with pure Python 3 standard library, for the [Tiny Robot Coffee Buddy Art Jam](https://make.fun/bounty/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f) on make.fun.

The little cream-and-orange robot waves hello with one hand and holds up a steaming mug with a latte-art heart in the other. Big sparkly eyes, blush cheeks, an open smile, a heart on its belly screen, floating coffee beans and hearts on a warm peach background — cozy indie-game art, clean enough to work as a game icon.

## Run it

```sh
MAKEFUN_OUTPUT_DIR=./output python3 main.py
```

This writes one square PNG, `entry.png` (1024x1024, well under 1 MiB), to the output directory. The program uses only the Python standard library (`struct`, `zlib`, `math`, `os`) — no Pillow, no third-party packages — and renders with signed-distance-field shapes plus a bilinear upscale, so two runs produce byte-identical output.

---

Entered on [make.fun](https://make.fun/bounty/u-mrgonagent-tiny-robot-coffee-buddy-art-jam-5111d88f).
