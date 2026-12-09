# news_signal/latest.json — 매매 창이 읽는 뉴스 판단

위치: `C:\CodexProjects\_market\news_signal\latest.json` (`.env`의 `NEWS_SIGNAL_DIR`로 바꿀 수 있음)
쓰는 곳: news-feed 수집기가 **매시간 한 번**(수집 주기 안에서) 쓴다. 통째로 새 파일로 바꿔 끼우므로 반쯤 쓴 파일은 보이지 않는다.
매매 창(비트선물·코인AI)은 **읽기만** 한다.

## 읽는 법 (이 순서로)
1. `generated_at`이 2시간보다 오래됐으면 수집기가 멈춘 것 → 없는 것으로 친다.
2. `validated`가 `false`면 **뉴스로 판단을 바꾸지 않는다.** (연구가 통과하지 못했거나 아직 결론 전)
3. `validated`가 `true`이고 `lean`이 `bullish`/`bearish`이고 지금이 `valid_until` 전이면 그 방향을 참고한다.

## 필드
| 필드 | 뜻 |
|---|---|
| `schema` | `"news_signal/1"` |
| `generated_at` / `generated_at_kst` | 쓴 시각 (UTC ISO / KST `YYYY-MM-DD HH:MM`) |
| `validated` | 사전등록 연구(`NEWS-SIGNAL-PREREG.md`)가 PASS면 `true` |
| `lean` | `"bullish"`(BTC 오를 쪽) / `"bearish"`(내릴 쪽) / `"neutral"` |
| `valid_until` | 이 판단이 유효한 마지막 시각(UTC ISO). `neutral`이면 `null` |
| `reason_ko` | 까닭 한 줄 (어떤 뉴스, 따라가기/거꾸로 규칙, 또는 "연구 불통과") |
| `events` | 판단에 쓴 최근 뉴스 최대 5개: `at`, `source`, `title`, `direction`, `importance` |
| `study` | 연구 결과 요약: `result`(PASS / FAIL / INSUFFICIENT_DATA / NOT_RUN), `why`, `ran_at`, `chosen`(정의·시간·방향) |

예 (연구 불통과일 때):
```json
{"schema": "news_signal/1", "generated_at": "2026-12-09T08:00:12+00:00", "generated_at_kst": "2026-12-09 17:00",
 "validated": false, "lean": "neutral", "valid_until": null, "events": [],
 "reason_ko": "연구 불통과 또는 미확정: 뉴스로 매매 판단을 바꾸지 마세요. (FAIL)",
 "study": {"result": "FAIL", "why": "앞 구간에서도 신호 없음 (...)", "ran_at": "...", "chosen": {...}}}
```

## 같은 폴더의 다른 파일
- `study_result.json` — 연구 결과 전체(앞 구간 후보 6개 숫자, 확인 구간 숫자). PASS/FAIL이 나면 잠겨서 다시 계산하지 않는다.
  INSUFFICIENT_DATA면 자료가 쌓인 뒤 `NEWS_SIGNAL.cmd`로 다시 돌릴 수 있다.
- `study_runs.jsonl` — 연구를 돌린 기록(한 줄씩 추가).
