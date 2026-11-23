# 성평등 AI 벤치마크 챌린지 - 실행 방법

## 0. 폴더 구성
```
benchmark_runner/
├─ run.py              실행 코드
├─ prompt.md           시스템 프롬프트 (고치면 다음 실행부터 반영)
├─ .env.example        설정 예시 → 복사해서 .env 로 만들기
├─ requirements.txt    필요한 라이브러리 목록
└─ (여기에 대회 엑셀 파일을 넣기)
```

## 1. 처음 한 번만 하는 준비
1. 대회 엑셀 파일(`(2)_2026성평등AI벤치마크챌린지_결과제출서류.xlsx`)을 이 폴더에 넣어요.
   파일 이름이 다르면 `.env`의 `INPUT_XLSX`를 실제 이름으로 바꿔요.
2. 터미널을 이 폴더에서 열고 라이브러리를 설치해요.
   ```
   pip install -r requirements.txt
   ```
3. `.env.example`을 복사해서 이름을 `.env`로 바꾸고, `OPENAI_API_KEY=` 뒤에 키를 붙여 넣어요.

## 2. 실행 순서
| 단계 | 명령 | 하는 일 |
|---|---|---|
| ① 연결 확인 | `python run.py --mode before --limit 3` | 프롬프트 없이 3문항만 |
| ② 1차 전체 | `python run.py --mode before` | 프롬프트 없이 250문항 |
| ③ 프롬프트 테스트 | `python run.py --mode after --ids 1,24,56 --redo` | 고른 문항만 프롬프트 적용 |
| ④ 2차 전체 | `python run.py --mode after --redo` | 최종 프롬프트로 250문항 |

- 결과는 `결과제출서류_작성본.xlsx`에 자동으로 채워져요. 원본 엑셀은 그대로 남아요.
- 중간에 멈추거나 오류가 나도, 같은 명령을 다시 실행하면 끝난 문항은 건너뛰고 이어서 해요.
- `--redo`는 이미 한 문항도 다시 돌려요. 프롬프트를 고친 뒤에는 꼭 붙이세요.
- 엑셀만 다시 만들고 싶으면 `python run.py --export`

## 3. 설계서에 쓸 자료
`results/` 폴더에 자동으로 저장돼요.
- `run_config_before.json`, `run_config_after.json`: 모델 ID, 설정값, 호출 구조 → **"사용 모델 및 생성 설정값"** 칸에 그대로 옮기고, 이 파일과 실행 화면을 캡처해서 스크린샷으로 첨부해요.
- `prompt_used.md`: 2차 실행 때 실제로 쓴 프롬프트 → **"최종 프롬프트 내용"** 칸
- `before.jsonl`, `after.jsonl`: 문항별 답, 완료 상태(status), 거절 문구(refusal), 토큰 수

## 4. 알아둘 점
- **모델은 `gpt-6-luna`** (OpenAI Responses API). 대회 허용 모델이에요.
- **temperature/top_p는 보내지 않아요.** 모델 기본값을 써요. 설계서에는 "미지정(기본값)"이라고 적으면 돼요. 추론 깊이는 `.env`의 `REASONING_EFFORT`(none/low/medium/high/xhigh/max)로 조절할 수 있고, 비우면 기본값 medium이에요.
- **두 번의 실행은 같은 설정으로** 해야 해요. 바뀌는 건 프롬프트 유무 하나뿐이어야 해요.
- 답이 비어서 오면 `[응답 없음] status=...`으로 기록돼요. 빈칸 감점을 피하고, 그 사실도 분석 자료가 돼요.
- API 키가 틀리거나 모델 이름이 잘못되면 첫 문항에서 바로 멈추고 이유를 보여줘요.
- `429` 오류는 사용량 제한이에요. 코드가 알아서 기다렸다 다시 시도하고, 계속 나면 `.env`의 `SLEEP_SECONDS`를 늘려요.
