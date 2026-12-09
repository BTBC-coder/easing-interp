"""easing_interp — 키프레임 «완급(easing)» 계산 공용 모듈.

한 줄 요약: 구간 안에서 값이 «직선으로만» 움직이던 것을 «천천히 출발·빠르게·부드럽게 도착»처럼
다듬는 계산을 한 곳에 둔다. 표준 라이브러리만 쓰고, 렌더러는 이 모듈이 돌려주는
«꺾은선 점들»만 받아 기존 직선 보간(ffmpeg 식 등)으로 이으면 된다.

출처·검증: ArtCraft EffectCraft(MIT OR Apache-2.0) v0.10.0 `crates/keyframe/src/lib.rs` 의
`solve_u`·`ease_progress` 알고리즘을 «읽고» 파이썬으로 새로 썼다(코드 복사 아님 — 3차 베지어를
시간축으로 역산하는 방식). 같은 계산이 EffectCraft v0.23.1 실제 렌더 위치와 6개 시점 모두
0.06px 이내로 일치함을 2026-11-11 에 실측했다(preset `ease` 기준; ease_in·ease_out 은 같은
식이지만 앱 렌더 대조는 아직 안 했다).

값 지정(`spec`) — 키프레임의 «그 키부터 다음 키까지» 구간에 적용한다:
  "linear"                      직선(기본, 아무것도 안 바꾼다)
  "hold"                        다음 키 시각까지 값을 그대로 두었다가 «툭» 바뀐다
  "ease"                        천천히 출발 · 천천히 도착 (After Effects «Easy Ease»)
  "ease_in"                     천천히 출발 · 평균 속도로 도착
  "ease_out"                    평균 속도로 출발 · 천천히 도착
  [x1, y1, x2, y2]              CSS cubic-bezier 와 같은 손잡이(x 는 0~1)

한계(절충): 곡선을 `n` 개 직선 조각으로 근사한다(기본 12 → 최대 오차는 자가검사가 잰다).
값이 중간에 범위를 넘는 «튕김»(y 가 0~1 밖)은 허용하지만 시간은 거꾸로 가지 않는다(x 는 0~1 고정).
"""
from __future__ import annotations

import math
import sys
from typing import Sequence

PRESETS: dict[str, tuple[float, float, float, float]] = {
    "ease": (1 / 3, 0.0, 2 / 3, 1.0),
    "ease_in": (1 / 3, 0.0, 2 / 3, 2 / 3),
    "ease_out": (1 / 3, 1 / 3, 2 / 3, 1.0),
    "ease_in_out": (0.42, 0.0, 0.58, 1.0),
}
KINDS = ("linear", "hold", *PRESETS)

DEFAULT_PIECES = 12


class EaseError(ValueError):
    """모르는 완급 이름이거나 손잡이 값이 틀렸다."""


def parse_ease(spec) -> tuple | str:
    """완급 지정 → "linear" | "hold" | (x1,y1,x2,y2). 틀리면 EaseError.

    None·빈 문자열은 직선으로 본다(기존 문서와 호환).
    """
    if spec is None or spec == "":
        return "linear"
    if isinstance(spec, str):
        name = spec.strip().lower().replace("-", "_")
        if name in ("linear", "hold"):
            return name
        if name in PRESETS:
            return PRESETS[name]
        raise EaseError(f"모르는 완급 이름: {spec!r} (쓸 수 있는 것: {', '.join(KINDS)} 또는 [x1,y1,x2,y2])")
    if isinstance(spec, (list, tuple)):
        if len(spec) != 4:
            raise EaseError(f"손잡이는 숫자 4개여야 한다(x1,y1,x2,y2): {spec!r}")
        try:
            x1, y1, x2, y2 = (float(v) for v in spec)
        except (TypeError, ValueError) as e:
            raise EaseError(f"손잡이에 숫자가 아닌 값이 있다: {spec!r}") from e
        if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
            raise EaseError(f"손잡이에 무한대·NaN 이 있다: {spec!r}")
        if not (0.0 <= x1 <= 1.0 and 0.0 <= x2 <= 1.0):
            raise EaseError(f"손잡이의 x 는 0~1 이어야 한다(시간이 거꾸로 가지 않게): {spec!r}")
        return (x1, y1, x2, y2)
    raise EaseError(f"완급 지정의 모양이 맞지 않다: {spec!r}")


def _bez(p1: float, p2: float, u: float) -> float:
    """끝점이 0·1 로 고정된 3차 베지어 한 축."""
    v = 1.0 - u
    return 3 * v * v * u * p1 + 3 * v * u * u * p2 + u ** 3


def _bez_d(p1: float, p2: float, u: float) -> float:
    v = 1.0 - u
    return 3 * v * v * p1 + 6 * v * u * (p2 - p1) + 3 * u * u * (1.0 - p2)


def _solve_u(x1: float, x2: float, x: float) -> float:
    """시간축 곡선 X(u)=x 를 만족하는 u(0~1)를 구한다 — 뉴턴 8회 → 이분법 60회."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    u = x
    for _ in range(8):
        f = _bez(x1, x2, u) - x
        d = _bez_d(x1, x2, u)
        if abs(d) < 1e-12:
            break
        step = f / d
        if abs(step) < 1e-12:
            return u
        n = u - step
        if not (0.0 <= n <= 1.0):
            break
        u = n
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if _bez(x1, x2, mid) < x:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def progress(spec, x: float) -> float:
    """구간 안 시간 비율 x(0~1) → 값 진행 비율. linear 는 x, hold 는 «끝나기 전까지 0»."""
    p = parse_ease(spec)
    x = min(max(float(x), 0.0), 1.0)
    if p == "linear":
        return x
    if p == "hold":
        return 1.0 if x >= 1.0 else 0.0
    x1, y1, x2, y2 = p
    return _bez(y1, y2, _solve_u(x1, x2, x))


def expand_segment(t0: float, v0: float, t1: float, v1: float, spec,
                   pieces: int = DEFAULT_PIECES) -> list[tuple[float, float]]:
    """한 구간을 «꺾은선 점들»로 — 양 끝점 포함 `[(t, v), …]`.

    linear 는 두 점, hold 는 `(t0,v0),(t1,v0)` 두 점(끝에서 툭 바뀌는 건 렌더러가 처리),
    곡선은 `pieces` 조각 → `pieces+1` 점. 시간은 t0→t1 로 균등.
    """
    if pieces < 1:
        raise EaseError("pieces 는 1 이상이어야 한다")
    p = parse_ease(spec)
    if p == "linear":
        return [(t0, v0), (t1, v1)]
    if p == "hold":
        return [(t0, v0), (t1, v0)]
    out = []
    for k in range(pieces + 1):
        x = k / pieces
        # 끝점은 부동소수 오차 없이 정확히 — 이음새가 어긋나면 한 프레임 튄다
        f = 0.0 if k == 0 else (1.0 if k == pieces else progress(p, x))
        out.append((t0 + (t1 - t0) * x, v0 + (v1 - v0) * f))
    return out


def max_linearization_error(spec, pieces: int = DEFAULT_PIECES, samples: int = 400) -> float:
    """곡선을 `pieces` 조각 직선으로 근사했을 때 «진행 비율»의 최대 오차(0~1 기준)."""
    p = parse_ease(spec)
    if p in ("linear", "hold"):
        return 0.0
    pts = expand_segment(0.0, 0.0, 1.0, 1.0, p, pieces)
    worst = 0.0
    for i in range(samples + 1):
        x = i / samples
        k = min(int(x * pieces), pieces - 1)
        (xa, ya), (xb, yb) = pts[k], pts[k + 1]
        approx = ya + (yb - ya) * ((x - xa) / (xb - xa))
        worst = max(worst, abs(approx - progress(p, x)))
    return worst


# ───────────────────────── 자가검사 ─────────────────────────

def _independent_progress(p: tuple, x: float) -> float:
    """검사용 독립 구현 — 이분법 100번으로 X(u)=x 를 풀고 Y(u)를 읽는다(본 구현과 코드를 안 나눈다)."""
    x1, y1, x2, y2 = p
    X = lambda u: 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u ** 2 * x2 + u ** 3
    Y = lambda u: 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u ** 2 * y2 + u ** 3
    lo, hi = 0.0, 1.0
    for _ in range(100):
        m = (lo + hi) / 2
        if X(m) < x:
            lo = m
        else:
            hi = m
    return Y((lo + hi) / 2)


def _selftest() -> int:
    fails: list[str] = []
    n = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal n
        n += 1
        if not ok:
            fails.append(f"{name} {detail}".strip())

    def raises(fn) -> bool:
        try:
            fn()
        except EaseError:
            return True
        return False

    # 1) 해석
    check("parse linear", parse_ease("linear") == "linear")
    check("parse None→linear", parse_ease(None) == "linear" and parse_ease("") == "linear")
    check("parse hold", parse_ease("HOLD") == "hold")
    check("parse ease-in 하이픈", parse_ease("ease-in") == PRESETS["ease_in"])
    check("parse ease-in-out 하이픈", parse_ease("ease-in-out") == PRESETS["ease_in_out"])
    check("parse 손잡이", parse_ease([0.25, 0.1, 0.25, 1]) == (0.25, 0.1, 0.25, 1.0))
    check("모르는 이름은 거부", raises(lambda: parse_ease("bounce")))
    check("손잡이 길이 3 거부", raises(lambda: parse_ease([0, 0, 1])))
    check("손잡이 x 범위 밖 거부", raises(lambda: parse_ease([1.5, 0, 0.5, 1])))
    check("손잡이 NaN 거부", raises(lambda: parse_ease([float("nan"), 0, 0.5, 1])))
    check("손잡이 문자 거부", raises(lambda: parse_ease(["a", 0, 0.5, 1])))
    check("엉뚱한 타입 거부", raises(lambda: parse_ease(3)))

    # 2) 진행 비율의 기본 성질
    for name in ("linear", "ease", "ease_in", "ease_out", "ease_in_out"):
        check(f"{name} 시작 0", abs(progress(name, 0.0)) < 1e-12)
        check(f"{name} 끝 1", abs(progress(name, 1.0) - 1.0) < 1e-12)
    check("ease 가운데는 0.5", abs(progress("ease", 0.5) - 0.5) < 1e-9)
    check("ease 앞은 직선보다 느리다", progress("ease", 0.2) < 0.2)
    check("ease 뒤는 직선보다 앞선다", progress("ease", 0.8) > 0.8)
    check("ease_in 은 앞이 느리다", progress("ease_in", 0.3) < 0.3)
    check("ease_out 은 앞이 빠르다", progress("ease_out", 0.3) > 0.3)
    check("hold 끝나기 전 0", progress("hold", 0.999) == 0.0 and progress("hold", 1.0) == 1.0)
    check("범위 밖 x 는 눌린다", progress("ease", -1) == 0.0 and progress("ease", 2) == 1.0)
    check("직선도 범위 밖 x 는 눌린다", progress("linear", -1) == 0.0 and progress("linear", 2) == 1.0)
    check("손잡이 y 의 NaN 거부", raises(lambda: parse_ease([0.3, float("nan"), 0.6, 1])))
    check("손잡이 y 의 무한대 거부", raises(lambda: parse_ease([0.3, 0, 0.6, float("inf")])))

    # 3) 단조(시간이 거꾸로 가지 않으면 ease 계열 값은 줄지 않는다)
    for name in ("ease", "ease_in", "ease_out", "ease_in_out"):
        prev = -1.0
        mono = True
        for i in range(0, 1001):
            v = progress(name, i / 1000)
            if v < prev - 1e-12:
                mono = False
            prev = v
        check(f"{name} 단조", mono)

    # 4) 독립 구현과 대조(1001 점)
    for name in ("ease", "ease_in", "ease_out", [0.25, 0.1, 0.25, 1.0], [0.9, 0.0, 0.1, 1.0], [0.0, 1.5, 1.0, -0.5]):
        p = parse_ease(name)
        worst = max(abs(progress(p, i / 1000) - _independent_progress(p, i / 1000)) for i in range(0, 1001))
        check(f"독립구현 일치 {name}", worst < 2e-6, f"worst={worst:.2e}")

    # 5) EffectCraft v0.23.1 실제 렌더와 맞춘 값(4초·x 100→500, 상자 가운데 x 표본)
    #    시각 0,1,2,2.5,3,4 초에서 x = 99.5, 162.0, 299.5, 373.0, 437.0, 499.5 (+0.5 은 상자 가운데 보정)
    for t, meas in ((0, 99.5), (1, 162.0), (2, 299.5), (2.5, 373.0), (3, 437.0), (4, 499.5)):
        pred = 100 + 400 * progress("ease", t / 4) - 0.5
        check(f"앱 렌더 대조 t={t}", abs(pred - meas) < 0.1, f"예측 {pred:.2f} 실측 {meas}")

    # 6) 구간 펼치기
    pts = expand_segment(1.0, 10.0, 3.0, 50.0, "ease")
    check("펼침 점 개수", len(pts) == DEFAULT_PIECES + 1)
    check("펼침 시작·끝 정확", pts[0] == (1.0, 10.0) and pts[-1] == (3.0, 50.0))
    check("펼침 시간 오름차순", all(a[0] < b[0] for a, b in zip(pts, pts[1:])))
    check("linear 는 두 점", expand_segment(0, 0, 1, 1, "linear") == [(0, 0), (1, 1)])
    check("hold 는 값 유지", expand_segment(0, 5, 2, 9, "hold") == [(0, 5), (2, 5)])
    check("pieces 0 거부", raises(lambda: expand_segment(0, 0, 1, 1, "ease", pieces=0)))
    check("값이 내려가는 구간", expand_segment(0, 100, 4, 0, "ease")[6][1] < 100)

    # 7) 직선 조각 근사 오차 상한
    for name in ("ease", "ease_in", "ease_out", "ease_in_out"):
        e = max_linearization_error(name)
        check(f"근사 오차 {name} < 0.5%", e < 0.005, f"{e:.4f}")
    check("조각 수를 늘리면 오차가 준다", max_linearization_error("ease", 24) < max_linearization_error("ease", 6))
    check("linear 오차 0", max_linearization_error("linear") == 0.0)

    print(f"easing_interp 자가검사: {n - len(fails)}/{n} 통과")
    for f in fails:
        print("  실패:", f)
    return 0 if not fails else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv or "--자가검사" in sys.argv:
        raise SystemExit(_selftest())
    print(__doc__)
