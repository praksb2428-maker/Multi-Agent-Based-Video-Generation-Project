# 이미지·영상 공통 프롬프트 하네스

주제와 이미지/영상 용도를 입력하면 GPT가 포지티브·네거티브 완성안을 함께 작성합니다. 두 본문 전체를 한 번에 승인한 후 다듬기 → 정밀도 1·2차 검토 → 영어 번역 → 의미 3차 검토를 거쳐 영어 프롬프트 쌍을 제공합니다. 현재 계약은 6입니다. 이미지·영상은 사용자가 외부 도구에서 생성합니다.

## 설치와 실행

Python 3.12 기준, 런타임은 표준 라이브러리만 사용합니다. 아래 명령은 이 폴더에서 실행합니다.

```powershell
python -m venv .venv
Copy-Item .env.example .env
```

서버 전용 `.env`에 본인의 `OPENAI_API_KEY`를 입력합니다. `OPENAI_TEXT_MODEL=gpt-4o`가 검증에 사용된 설정입니다. 키는 웹 입력란이나 Git에 넣지 마세요.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 app.py --port 8766
```

[로컬 화면](http://127.0.0.1:8766/harness)에서 용도·주제를 입력하고 텍스트 API 사용 확인 후 시작합니다. 최초 1회 호출 후 두 완성안을 읽고, 동의할 때만 의도 확인과 승인 버튼으로 진행하세요. 거절하면 주제를 수정해 새 작업을 시작합니다. 이전 스토리보드 서버가 8766 포트를 사용 중이면 먼저 종료하거나 다른 포트를 지정하세요.

정상 6회, 조건부 수리 포함 최대 7회의 유료 텍스트 호출을 사용합니다. 호출 횟수 제한은 달러 상한이 아닙니다. 실패·불확실·unknown에는 자동 재시도하지 않습니다. 최종 영어 출력의 품질은 주제와 생성 모델에 따라 달라지며, 모든 생성 모델의 네거티브 입력 지원을 보장하지 않습니다.

## 검사

Node.js는 UI 검사에만 필요합니다. 공개 검사는 합성 데이터·모의 HTTP를 사용하며 실제 GPT를 호출하지 않습니다.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -W error::ResourceWarning -m unittest discover -s tests -v
node --test tests/test_harness_base_ui.js tests/test_prompt_pipeline_ui.js
```

개인 로컬 결과·실 API 원응답 기반 회귀 자료는 공개본에서 제외했습니다. 공개 검사의 개수와 실제 API 검증 범위는 [최종 보고서](../final-report.md#62-성능-평가)에 따릅니다. 현재 계약 6의 실제 API 검증은 두 초안 표시·승인 대기까지이며, 승인 후 영어 출력 전체는 이전 계약에서 확인했습니다.

[설계](docs/architecture.md) · [역할과 API 흐름](docs/prompt-api-workflow.md) · [계약 6 상세](docs/agent-blueprints-v4/13-server-owned-draft-structure.md) · [최종 보고서](../final-report.md)
