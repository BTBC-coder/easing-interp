# easing-interp

[![tests](https://github.com/BTBC-coder/easing-interp/actions/workflows/test.yml/badge.svg)](https://github.com/BTBC-coder/easing-interp/actions/workflows/test.yml)

영상 키프레임 사이를 **직선 대신 «천천히 출발·부드럽게 도착»** 으로 움직이게 하는 완급(easing) 계산 모듈입니다.
곡선을 짧은 직선 조각(꺾은선 점들)으로 바꿔 주므로, 직선 보간만 아는 렌더러(ffmpeg 식 등)에도 그대로 넣을 수 있습니다.
파이썬 표준 라이브러리만 씁니다. 파일 하나입니다.

## 쓰는 법

```python
import easing_interp as e

e.progress("ease", 0.5)                 # 구간 절반 시점의 진행률 → 0.5
pts = e.expand_segment(0, 0, 1, 100, "ease")   # 0초 0 → 1초 100 을 13개 점으로
e.max_linearization_error("ease")       # 직선 조각 근사의 최대 오차 → 약 0.0048
```

지원하는 완급 지정:

| 지정 | 뜻 |
|---|---|
| `"linear"` | 직선(기본) |
| `"hold"` | 다음 키까지 값을 유지했다가 툭 바뀜 |
| `"ease"` | 천천히 출발 · 천천히 도착 |
| `"ease_in"` / `"ease_out"` | 한쪽만 천천히 |
| `[x1, y1, x2, y2]` | CSS `cubic-bezier` 와 같은 손잡이 |

자가검사: `python easing_interp.py --self-test`

## 출처

3차 베지어를 시간축으로 역산하는 방식은 [EffectCraft](https://github.com/storytold/effectcraft)(MIT OR Apache-2.0)의 keyframe 크레이트를 읽고 파이썬으로 새로 썼습니다(코드 복사 아님). 좋은 원본을 공개해 준 분들께 감사드립니다.

## 기여

[CONTRIBUTING.md](CONTRIBUTING.md) 를 봐 주세요. 새 프리셋 제안, 다른 렌더러(After Effects 식·CSS 키프레임) 내보내기 예제를 환영합니다.

## 라이선스

MIT

### FFmpeg 예제 / FFmpeg example

`expand_segment()`의 점을 직선으로 이어 흰 사각형을 움직입니다.
Run this from the repository root with FFmpeg on your PATH. Each `if` selects
one line segment using the frame time `t` in seconds. The quotes around the
expression keep its commas inside the `overlay` filter's `x` argument.

```python
import subprocess
from easing_interp import expand_segment

points = expand_segment(0, 0, 1, 160, "ease", pieces=4)
x = str(points[-1][1])  # Hold the final position after the segment.
for (t0, x0), (t1, x1) in reversed(list(zip(points, points[1:]))):
    line = f"{x0}+({x1-x0})*(t-{t0})/({t1-t0})"
    x = f"if(lt(t,{t1}),{line},{x})"

subprocess.run([
    "ffmpeg", "-f", "lavfi", "-i", "color=black:s=192x32:r=20:d=1.2",
    "-f", "lavfi", "-i", "color=white:s=8x8:r=20:d=1.2",
    "-filter_complex", f"overlay=x='{x}':y=12:format=yuv444",
    "-c:v", "ffv1", "motion.mkv",
], check=True)
```

## English

A tiny, dependency-free Python module that turns keyframe easing (ease, ease-in/out, hold, CSS-style cubic-bezier) into polyline points, so renderers that only support linear interpolation (e.g. ffmpeg expressions) can still produce smooth motion. Run `python easing_interp.py --self-test`. Contributions welcome — see CONTRIBUTING.md.
