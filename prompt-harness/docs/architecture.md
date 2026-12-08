# 현재 프롬프트 하네스 구조

2026-12-08 · 원문 바로 보강 계약6 / 예시 선행 계약7

```mermaid
flowchart TD
    accTitle: 프롬프트 하네스의 에이전트별 최신 워크플로우
    accDescr: 코드 관리자 아래에서 원문 바로 보강과 예시 선택을 지원하며 사용자 승인 후 작성, 정밀 검토, 번역과 의미 검토를 진행한다.
    subgraph C["coordinator · Python 코드 관리자"]
        A["사용자<br/>주제·이미지 또는 영상 용도 입력<br/>API 전송·호출 한도 동의"] --> M{"시작 방식"}
        M -->|바로 보강 · 계약6| H["intent_enhancer<br/>Positive·Negative 두 완성안 보강"]
        M -->|예시 선행 · 계약7| X["intent_enhancer<br/>예시 4개 생성"]
        X --> Y["사용자<br/>예시 하나 선택"]
        Y --> H
        H --> G{"사용자<br/>두 본문 전체 의도 승인"}
        G -->|승인| W["polarity_writer<br/>승인본 다듬기"]
        G -->|거절| S["중단<br/>원문·조건을 보완해 새 작업 시작"]
        W --> R1{"precision_reviewer<br/>정밀도 1차 검토"}
        R1 -->|통과| R2{"precision_reviewer<br/>정밀도 2차 검토"}
        R1 -->|승인 범위 안에서 수리 가능| F["polarity_writer<br/>조건부 수리 1회"]
        F --> R2
        R1 -->|수리 불가·불확실| S
        R2 -->|통과| T["english_translator<br/>영어 Positive·Negative 번역"]
        R2 -->|실패·불확실| S
        T --> R3{"equivalence_reviewer<br/>원문·영문 의미 일치 3차 검토"}
        R3 -->|통과| O["최종 영어 프롬프트 쌍<br/>화면 표시·텍스트 내보내기"]
        R3 -->|실패·불확실| S
    end
```

바로 보강은 기존 계약6 시작 요청을 사용해 예시 생성·선택을 생략하고 enhance 단계로 진입한다. 예시 선행은 examples_first:true로 계약7에 진입한다. 두 경로의 보강과 두 본문 승인 이후 검토·번역은 같은 구현을 사용하며, 기존 결과와 승인·호출 이력은 유지한다. 공개 저장소에는 이미지 파일을 포함하지 않는다. 실패·불확실·unknown은 각 단계에서 중단하며 자동 재시도하지 않는다.

| 계층 | 파일 | 책임 |
| --- | --- | --- |
| 로컬 UI/HTTP | app.py, web/ | 주제·용도·호출 동의, 원문 바로 보강 또는 예시4개 단일 선택, 두 완성안 동시 표시와 일괄 승인, 결과·검토 이력 |
| 실행과 상태 | src/harness_runner.py, src/harness_store.py, src/prompt_pipeline.py | 작업·revision·SHA·잠금, 인간 승인, 단계 순서, 호출 상한과 중단 |
| 역할 지침 | src/prompt_agents.py, src/prompt_contract6.py | 보강·작성·정밀도 검토·번역·의미 검토용 GPT 지침과 출력 스키마 |
| 예시 선행 | src/prompt_examples.py | 예시 생성 모드·4개 응답 검사·단일 선택과 후보 결속·선택 원문 구성 |
| 참고 문맥 | src/prompt_references.py, references/prompt-enhancement/ | 고정 TXT3종의 SHA 검증, 분야·스타일 후보 선택, strong/light 반영 정책 |
| 계약/근거 | src/prompt_contract6.py, src/prompt_grounding.py, src/prompt_contract4.py, src/prompt_contract5.py | 최초 두 본문의 서버 구조화, 승인 정본, 단위/order·극성·서버 인용 범위, 과거 기록 검증 |
| 모델 통신 | src/prompt_api.py | 서버 전용 키/모델 설정, 고정 OpenAI Responses HTTPS, strict JSON schema, usage |
| 개발 검사 | tests/, scripts/ | 합성 회귀·모의 HTTP·UI 검사, 개발 기록과 설계 변경 확인 |

coordinator는 코드이고, 다섯 생성/검토 역할은 동일 설정의 GPT에 역할별 요청을 보낸다. 외부 도구를 스스로 선택하는 ReAct나 병렬 에이전트 대화 시스템은 아니다. 런타임은 Python 3.12 표준 라이브러리를 사용한다.

계약7의 최초 응답은 제목·설명으로 된 예시4개다. 후보 SHA·revision·만료와 단일 정수 인덱스를 검사하고, 기본 선택이나 자동 보강 없이 사용자 선택을 기다린다. 선택한 예시를 저장 결과에 결속하고 원래 주제와 함께 후속 문맥의 기준으로 유지한다. 미선택 예시는 후속 문맥에서 제외한다.

선택 후 보강 응답의 draft는 purpose/positive/negative만 포함한다. 서버가 두 본문 전체를 U1/U2와 순서로 구성하며, 승인 SHA에는 원문·선택 예시·용도·모델 결속·정확한 본문과 후보가 포함된다. 예시 선택과 본문 의도 승인은 별개다. 승인하지 않은 부가 설명을 후속 조건으로 사용하지 않는다.

새 계약7의 정상 호출은 examples → enhance → compose → review1 → review2 → translate → review3의 7회다. examples 뒤에는 단일 선택을, enhance 뒤에는 두 본문 전체의 승인을 기다린다. review1이 승인 범위 안에서 수리 가능한 부족함을 발견한 때만 refine 1회를 추가해 최대8회다. 기존 계약6은 예시 단계 없이 정상6회/최대7회다. 승인 필요·검토 실패·불확실·취소·unknown에는 중단한다. 성공한 review3 뒤에만 영어 쌍의 내보내기를 허용한다.

두 본문 합계 최대9000자, 사용자 입력 최대2000자, 네트워크 timeout90초·응답1MB다. 고정 endpoint, tools=[], tool_choice=none, store=false, 무자동재시도·무리다이렉트·무환경프록시를 적용한다. 해시는 변경 감지이며 인증이나 의미 정확도 증명이 아니다. 계약7 최대8회와 계약6 최대7회는 금액 상한이 아니다.

수동 결과 제출용 기본 하네스와 이전 계약 기록 조회 코드는 남아 있으나, 현재 API 작업에서 수동 승인·결과 제출로 모델 검토를 우회할 수 없다. 기존 계약6의 대기·완료 작업은 원래 승인·호출 규칙을 유지한다. 계약5 이하의 대기 작업을 새 계약으로 재개하지 않는다. 개인 환경과 결과는 Git 제외 workspace에만 저장한다.

새 API 작업은 원문·용도에 맞게 선택한 실제 TXT 문구·우선순위·강도·SHA를 스냅샷으로 저장한다. 계약7은 예시 선택 후 원래 주제와 선택 예시를 합친 문맥으로 참고자료를 다시 선택·결속하고, 실제 TXT 문구는 최초 보강 요청의 `reference_library`에만 전달한다. 예시 생성에는 TXT 문구를 넣지 않는다. 혼합 스타일은 공통 표현을 제공하며 사용자 원문과 실제 의미 적합성을 우선한다. 이후 단계에는 참고자료를 다시 넣지 않고 승인된 두 본문을 사용한다. 공개 선택 메타데이터는 GPT가 실제 사용한 모든 어휘의 출처 증명이 아니다. [선택 기준과 한계](reference-enhancement.md).

계약6의 최초 보강은 포지티브의 대상·행동·공간·조명·재질 관계와 네거티브의 대상별 실패 양상을 구체적으로 제안한다. 작성·번역은 승인된 세부 의미와 한정 표현을 보존한다. 새 조건은 승인 전에 실제 본문과 설명에 드러내며, 분량 기준으로 승인본을 확장하지 않는다. [포지티브 기준](positive-detail.md) · [네거티브 기준](negative-detail.md).

선택적 취향 미정은 보강 제안으로 다루고 원문의 명시 조건이 충돌할 때만 질문하도록 지시한다. 질문이 있던 과거 작업의 gate는 유지한다. UI는 질문 차단과 영어 출력의 대기·진행·실패를 구분한다. `prompt_api.py`는 직접 또는 URLError에 감싼 Windows10013 연결 거부를 `network_access_denied`로 표시하면서 unknown·호출 누계·무재시도를 유지한다. 서버는 일반 사용자 네트워크 환경에서 실행한다.

공개본은 합성·모의 검사만 포함한다. 예시 선택 계약7의 구현·검증 범위는 [새 기능 안내](four-examples.md)를 따른다. 사용자가 제공한 화면에서 예시·보강·영어 두 본문 표시를 확인했으나 실제 의미 정확도나 외부 생성 품질을 보증하지 않는다. 기존 계약6의 검증은 [최종 보고서](../../README.md)와 [검토 기록](../../docs/final-report-review.md)에 기록한 범위로 보존한다.
