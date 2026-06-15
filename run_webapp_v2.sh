#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
# --reload: 파이썬 코드(webapp_v2/src) 변경 시에만 자동 재시작.
#  세션·설정 데이터(json/jsonl/sessions)는 감시 대상이 아니라 영향 없음.
#  주의: 코드가 바뀌어 재시작되면 진행 중이던 백그라운드 작업은 중단됩니다.
exec .venv/bin/uvicorn webapp_v2.server:app --host 127.0.0.1 --port 8001 \
  --reload --reload-dir webapp_v2 --reload-dir src \
  --reload-include '*.py' "$@"
