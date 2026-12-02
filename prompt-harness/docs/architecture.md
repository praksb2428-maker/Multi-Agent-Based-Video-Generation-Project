# 현재 프롬프트 하네스 구조

2026-12-02 · 계약 6 · 참고자료·상세화·오류 안내 반영

![현재 흐름](../../assets/prompt-workflow.svg)

| 계층 | 파일 | 책임 |
| --- | --- | --- |
| 로컬 UI/HTTP | app.py, web/ | 주제·용도·호출 동의, 두 완성안 동시 표시와 일괄 승인, 결과·검토 이력 |
| 실행과 상태 | src/harness_runner.py, src/harness_store.py, src/prompt_pipeline.py | 작업·revision·SHA·잠금, 인간 승인, 단계 순서, 호출 상한과 중단 |
| 역할 지침 | src/prompt_agents.py, src/prompt_contract6.py | 보강·작성·정밀도 검토·번역·의미 검토용 GPT 지침과 출력 스키마 |
| 참고 문맥 | src/prompt_references.py, references/prompt-enhancement/ | 고정 TXT3종의 SHA 검증, 분야·스타일 후보 선택, strong/light 반영 정책 |
| 계약/근거 | src/prompt_contract6.py, src/prompt_grounding.py, src/prompt_contract4.py, src/prompt_contract5.py | 최초 두 본문의 서버 구조화, 승인 정본, 단위/order·극성·서버 인용 범위, 과거 기록 검증 |
| 모델 통신 | src/prompt_api.py | 서버 전용 키/모델 설정, 고정 OpenAI Responses HTTPS, strict JSON schema, usage |
| 개발 검사 | tests/, scripts/ | 합성 회귀·모의 HTTP·UI 검사, 개발 기록과 설계 변경 확인 |

coordinator는 코드이고, 다섯 생성/검토 역할은 동일 설정의 GPT에 역할별 요청을 보낸다. 외부 도구를 스스로 선택하는 ReAct나 병렬 에이전트 대화 시스템은 아니다. 런타임은 Python 3.12 표준 라이브러리를 사용한다.

최초 응답 draft는 purpose/positive/negative만 포함한다. 서버가 두 본문 전체를 U1/U2와 순서로 구성하며, 승인 SHA에는 원문·용도·모델 결속·정확한 본문과 후보가 포함된다. 승인하지 않은 부가 설명을 후속 조건으로 사용하지 않는다.

정상 호출은 enhance → compose → review1 → review2 → translate → review3의 6회다. review1이 승인 범위 안에서 수리 가능한 부족함을 발견한 때만 refine 1회를 추가한다. 승인 필요·검토 실패·불확실·취소·unknown에는 중단한다. 성공한 review3 뒤에만 영어 쌍의 내보내기를 허용한다.

두 본문 합계 최대9000자, 입력 최대2000자, 네트워크 timeout90초·응답1MB다. 고정 endpoint, tools=[], tool_choice=none, store=false, 무자동재시도·무리다이렉트·무환경프록시를 적용한다. 해시는 변경 감지이며 인증이나 의미 정확도 증명이 아니다. 호출7회는 금액 상한이 아니다.

수동 결과 제출용 기본 하네스와 이전 계약 기록 조회 코드는 남아 있으나, 현재 API 작업에서 수동 승인·결과 제출로 모델 검토를 우회할 수 없다. 이전 계약의 대기 작업을 계약6으로 재개하지 않는다. 개인 환경과 결과는 Git 제외 workspace에만 저장한다.

새 API 작업은 원문·용도에 맞게 선택한 실제 TXT 문구·우선순위·강도·SHA를 스냅샷으로 저장하고 최초 보강 요청의 `reference_library`에만 전달한다. 혼합 스타일은 공통 표현을 제공하며 사용자 원문과 실제 의미 적합성을 우선한다. 이후 단계에는 참고자료를 다시 넣지 않고 승인된 두 본문을 사용한다. 공개 선택 메타데이터는 GPT가 실제 사용한 모든 어휘의 출처 증명이 아니다. [선택 기준과 한계](reference-enhancement.md).

계약6의 최초 보강은 포지티브의 대상·행동·공간·조명·재질 관계와 네거티브의 대상별 실패 양상을 구체적으로 제안한다. 작성·번역은 승인된 세부 의미와 한정 표현을 보존한다. 새 조건은 승인 전에 실제 본문과 설명에 드러내며, 분량 기준으로 승인본을 확장하지 않는다. [포지티브 기준](positive-detail.md) · [네거티브 기준](negative-detail.md).

선택적 취향 미정은 보강 제안으로 다루고 원문의 명시 조건이 충돌할 때만 질문하도록 지시한다. 질문이 있던 과거 작업의 gate는 유지한다. UI는 질문 차단과 영어 출력의 대기·진행·실패를 구분한다. `prompt_api.py`는 직접 또는 URLError에 감싼 Windows10013 연결 거부를 `network_access_denied`로 표시하면서 unknown·호출 누계·무재시도를 유지한다. 서버는 일반 사용자 네트워크 환경에서 실행한다.

공개본은 합성·모의 검사만 포함한다. 기존 계약6 완료 기록은 이미지2건·영상1건이며 최신 상세화 적용 이미지1건의 실제6회 호출·3차 검토·영어 두 본문을 확인했다. 완료 영상은 양극성 상세화 전 지침이므로 최신 영상 전체 성공을 증명하지 않는다. 실제 의미 정확도나 외부 생성 품질을 합성 검사로 보증하지 않는다. [최종 보고서](../../final-report.md)와 [검토 기록](../../docs/final-report-review.md)에 범위를 명시한다.
