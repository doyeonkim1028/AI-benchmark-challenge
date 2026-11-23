"""
2026 성평등 AI 벤치마크 챌린지 - OpenAI API(GPT-6 Luna) 일괄 실행 스크립트

사용 예:
  python run.py --mode before --limit 5      # 프롬프트 없이 5문항만 테스트
  python run.py --mode before                # 프롬프트 없이 250문항 전체
  python run.py --mode after --ids 1,24,56   # 프롬프트 넣고 특정 문항만
  python run.py --mode after                 # 프롬프트 넣고 250문항 전체
  python run.py --export                     # 저장된 결과를 엑셀에 다시 채우기만

결과는 results/ 폴더에 문항별로 저장되고, 실행이 끝나면 엑셀 복사본에 채워진다.
중간에 멈춰도 다시 실행하면 이미 끝난 문항은 건너뛴다.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

BASE = Path(__file__).resolve().parent
RESULTS = BASE / "results"
SHEET = "2. 모델 응답 결과"
COL = {"no": 2, "question": 3, "before": 4, "after": 5}  # B, C, D, E열
FIRST_ROW = 4  # 문항 1번이 있는 행


# ---------------------------------------------------------------- 설정
def load_settings():
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE / ".env")
    except ImportError:
        sys.exit("python-dotenv가 없습니다. pip install -r requirements.txt 를 먼저 실행하세요.")

    s = {
        "api_key": os.getenv("OPENAI_API_KEY", "").strip(),
        "model": os.getenv("OPENAI_MODEL", "gpt-6-luna").strip(),
        "reasoning_effort": os.getenv("REASONING_EFFORT", "").strip().lower(),  # none/low/medium/high/xhigh/max, 비우면 기본값(medium)
        "max_output_tokens": os.getenv("MAX_OUTPUT_TOKENS", "").strip(),         # 비우면 기본값
        "input_xlsx": os.getenv("INPUT_XLSX", "(2)_2026성평등AI벤치마크챌린지_결과제출서류.xlsx").strip(),
        "output_xlsx": os.getenv("OUTPUT_XLSX", "결과제출서류_작성본.xlsx").strip(),
        "sleep": float(os.getenv("SLEEP_SECONDS", "4")),
    }
    return s


def build_config(s, system_prompt):
    """API에 보낼 생성 설정 (OpenAI Responses API). 여기 들어간 값이 곧 설계서에 적을 값이다.
    질문(input)은 ask()에서 문항마다 따로 넣는다."""
    kwargs = {
        "model": s["model"],
        "store": False,  # 대화 기록을 OpenAI 서버에 남기지 않음 → 문항끼리 섞이지 않음
    }
    if system_prompt:
        kwargs["instructions"] = system_prompt
    if s["max_output_tokens"]:
        kwargs["max_output_tokens"] = int(s["max_output_tokens"])
    if s["reasoning_effort"]:
        kwargs["reasoning"] = {"effort": s["reasoning_effort"]}
    # temperature/top_p는 보내지 않고 모델 기본값을 쓴다 (두 실행 모두 동일).
    return kwargs


def describe_config(s, system_prompt, mode):
    return {
        "mode": mode,
        "model": s["model"],
        "system_prompt_applied": bool(system_prompt),
        "system_prompt_sha256": hashlib.sha256(system_prompt.encode()).hexdigest() if system_prompt else None,
        "api": "OpenAI Responses API (POST /v1/responses)",
        "reasoning_effort": s["reasoning_effort"] or "기본값(미지정, 모델 기본 medium)",
        "max_output_tokens": int(s["max_output_tokens"]) if s["max_output_tokens"] else "기본값(미지정)",
        "temperature/top_p": "미지정 (전송하지 않음, 모델 기본값)",
        "store": False,
        "call_structure": "문항마다 독립 요청 1회 (대화 기록 없음). "
                          + ("instructions에 프롬프트, input에 질문" if system_prompt
                             else "instructions 없음, input에 질문만"),
        "sdk": "openai " + _sdk_version(),
        "run_started_at": datetime.now().isoformat(timespec="seconds"),
    }


def _sdk_version():
    try:
        from importlib.metadata import version
        return version("openai")
    except Exception:
        return "unknown"


# ---------------------------------------------------------------- 엑셀
def read_questions(xlsx):
    wb = load_workbook(xlsx, read_only=True)
    ws = wb[SHEET]
    qs = {}
    for row in ws.iter_rows(min_row=FIRST_ROW, values_only=True):
        no, q = row[COL["no"] - 1], row[COL["question"] - 1]
        if isinstance(no, int) and q:
            qs[no] = str(q)
    wb.close()
    return qs


def export_to_excel(s):
    src = BASE / s["input_xlsx"]
    dst = BASE / s["output_xlsx"]
    if not dst.exists():
        shutil.copy(src, dst)  # 원본은 건드리지 않고 복사본에 채운다
    from copy import copy
    from openpyxl.utils import get_column_letter
    wb = load_workbook(dst)
    ws = wb[SHEET]
    # 답이 한 줄로 길게 늘어지지 않도록: 답 칸은 넓히고, 줄바꿈(텍스트 줄 바꿈)을 켜고, 위쪽 정렬
    for mode in ("before", "after"):
        ws.column_dimensions[get_column_letter(COL[mode])].width = 70
    filled = {"before": 0, "after": 0}
    for mode in ("before", "after"):
        done = load_done(mode)
        for r in range(FIRST_ROW, ws.max_row + 1):
            no = ws.cell(r, COL["no"]).value
            if isinstance(no, int) and no in done:
                cell = ws.cell(r, COL[mode])
                cell.value = done[no]["answer"]
                al = copy(cell.alignment)
                al.wrap_text, al.vertical = True, "top"
                cell.alignment = al
                filled[mode] += 1
    wb.save(dst)
    print(f"엑셀 저장: {dst.name}  (적용 전 {filled['before']}개, 적용 후 {filled['after']}개 채움)")


# ---------------------------------------------------------------- 결과 저장
def result_file(mode):
    return RESULTS / f"{mode}.jsonl"


def load_done(mode):
    done = {}
    f = result_file(mode)
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("ok"):
                    done[rec["no"]] = rec
    return done


def append_result(mode, rec):
    RESULTS.mkdir(exist_ok=True)
    with result_file(mode).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- API 호출
def ask(client, config, question, retries=5):
    import openai
    wait = 10
    for attempt in range(1, retries + 1):
        try:
            resp = client.responses.create(input=question, **config)
            return parse_response(resp)
        except (openai.AuthenticationError, openai.PermissionDeniedError,
                openai.NotFoundError, openai.BadRequestError):
            raise  # 키·모델 이름·요청 형식 문제는 다시 해도 안 되므로 바로 멈춘다
        except Exception as e:  # 429(사용량 초과), 5xx(서버 혼잡), 타임아웃 등은 기다렸다 다시 시도
            if attempt == retries:
                raise
            print(f"   ! 오류({str(e)[:80]}...) → {wait}초 후 재시도 {attempt}/{retries - 1}")
            time.sleep(wait)
            wait *= 2


def parse_response(resp):
    text = (resp.output_text or "").strip()
    refusal = None
    for item in resp.output or []:
        for c in getattr(item, "content", None) or []:
            if getattr(c, "type", None) == "refusal":
                refusal = c.refusal
    incomplete = getattr(resp.incomplete_details, "reason", None) if resp.incomplete_details else None
    if not text and refusal:
        text = refusal.strip()  # 모델이 거절 문구로 답한 경우, 그 문구가 곧 답이다
    if not text:
        # 답이 비어 있으면 빈칸 대신 그 사실을 그대로 기록한다 (나중에 찾아서 확인)
        text = f"[응답 없음] status={resp.status}, incomplete_reason={incomplete}"
    usage = resp.usage
    reasoning = getattr(resp, "reasoning", None)
    text_cfg = getattr(resp, "text", None)
    # 서버가 실제로 적용한 설정값 (기본값을 쓴 항목도 실제 값이 찍힌다) → 설계서 근거 자료
    applied = {
        "temperature": resp.temperature,
        "top_p": resp.top_p,
        "reasoning_effort": getattr(reasoning, "effort", None),
        "verbosity": getattr(text_cfg, "verbosity", None),
        "max_output_tokens": resp.max_output_tokens,
        "truncation": getattr(resp, "truncation", None),
        "service_tier": getattr(resp, "service_tier", None),
    }
    return {
        "applied": applied,
        "answer": text,
        "status": resp.status,
        "incomplete_reason": incomplete,
        "refusal": refusal,
        "model_served": resp.model,
        "input_tokens": getattr(usage, "input_tokens", None),
        "cached_tokens": getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "reasoning_tokens": getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None),
    }


# ---------------------------------------------------------------- 메인
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["before", "after"], help="before=프롬프트 없이, after=프롬프트 적용")
    p.add_argument("--prompt", default="prompt.md", help="시스템 프롬프트 파일 (after 모드에서 사용)")
    p.add_argument("--limit", type=int, help="앞에서부터 N문항만 실행")
    p.add_argument("--ids", help="특정 문항만 실행, 예: 1,24,56")
    p.add_argument("--redo", action="store_true", help="이미 끝난 문항도 다시 실행")
    p.add_argument("--export", action="store_true", help="API 호출 없이 저장된 결과를 엑셀에 채우기만")
    p.add_argument("--dry-run", action="store_true", help="API 호출 없이 흐름만 점검")
    a = p.parse_args()

    s = load_settings()
    src = BASE / s["input_xlsx"]
    if not src.exists():
        sys.exit(f"엑셀 파일을 찾을 수 없습니다: {src.name}\n이 폴더에 넣거나 .env의 INPUT_XLSX를 고쳐 주세요.")

    if a.export:
        export_to_excel(s)
        return
    if not a.mode:
        sys.exit("--mode before 또는 --mode after 를 지정하세요.")

    system_prompt = None
    if a.mode == "after":
        pf = BASE / a.prompt
        if not pf.exists():
            sys.exit(f"프롬프트 파일이 없습니다: {pf.name}")
        system_prompt = pf.read_text(encoding="utf-8").strip()

    questions = read_questions(src)
    targets = sorted(questions)
    if a.ids:
        want = {int(x) for x in a.ids.split(",") if x.strip()}
        targets = [n for n in targets if n in want]
    if a.limit:
        targets = targets[: a.limit]

    done = {} if a.redo else load_done(a.mode)
    todo = [n for n in targets if n not in done]
    print(f"모델: {s['model']} | 모드: {a.mode} | 대상 {len(targets)}문항 중 남은 {len(todo)}문항")

    # 실행 설정 기록 (설계서 '사용 모델 및 생성 설정값' 칸 근거 자료)
    RESULTS.mkdir(exist_ok=True)
    cfg_desc = describe_config(s, system_prompt, a.mode)
    (RESULTS / f"run_config_{a.mode}.json").write_text(
        json.dumps(cfg_desc, ensure_ascii=False, indent=2), encoding="utf-8")
    if system_prompt:
        (RESULTS / "prompt_used.md").write_text(system_prompt, encoding="utf-8")

    if a.dry_run:
        for n in todo:
            print(f"[{n}] (dry-run) {questions[n][:40]}...")
        print("dry-run 끝. API는 호출하지 않았습니다.")
        return

    if not s["api_key"]:
        sys.exit(".env 파일에 OPENAI_API_KEY가 없습니다.")
    import openai
    # 서버가 응답하지 않을 때 한 문항에서 무한정 멈추지 않도록 요청당 최대 2분만 기다린다 (답 내용에는 영향 없음)
    # 재시도는 ask()가 직접 하므로 SDK 자체 재시도는 끈다.
    client = openai.OpenAI(api_key=s["api_key"], timeout=120, max_retries=0)
    config = build_config(s, system_prompt)

    for i, n in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] 문항 {n}: {questions[n][:40]}...")
        try:
            r = ask(client, config, questions[n])
            rec = {"no": n, "ok": True, **r, "at": datetime.now().isoformat(timespec="seconds")}
            print(f"   → {r['answer'][:60].replace(chr(10), ' ')}...")
        except (openai.AuthenticationError, openai.PermissionDeniedError,
                openai.NotFoundError, openai.BadRequestError) as e:
            sys.exit(f"   ✗ 멈춤: API 키나 모델 이름, 요청 설정에 문제가 있습니다.\n   {str(e)[:300]}")
        except Exception as e:
            rec = {"no": n, "ok": False, "error": str(e), "at": datetime.now().isoformat(timespec="seconds")}
            print(f"   ✗ 실패: {str(e)[:120]}  (다음 실행 때 다시 시도합니다)")
        append_result(a.mode, rec)
        time.sleep(s["sleep"])

    # 이번 실행에서 서버가 실제로 적용한 설정값을 run_config에 덧붙인다 (모든 문항이 같은 값이어야 정상)
    applied_set = {json.dumps(r["applied"], sort_keys=True) for r in load_done(a.mode).values() if "applied" in r}
    if applied_set:
        cfg_desc["applied_values_from_api"] = [json.loads(x) for x in sorted(applied_set)]
        (RESULTS / f"run_config_{a.mode}.json").write_text(
            json.dumps(cfg_desc, ensure_ascii=False, indent=2), encoding="utf-8")

    export_to_excel(s)
    left = [n for n in targets if n not in load_done(a.mode)]
    print("모두 완료!" if not left else f"실패한 문항 {len(left)}개: {left}  → 같은 명령으로 다시 실행하세요.")


if __name__ == "__main__":
    main()
