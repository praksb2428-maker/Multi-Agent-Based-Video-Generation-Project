# 이미지·영상 프롬프트 엔지니어링 프로젝트

주제 하나로 GPT가 예시 4개를 먼저 작성하고, 사용자가 선택한 하나를 포지티브·네거티브 완성안으로 보강하는 로컬 하네스입니다. 두 본문 전체의 사용자 승인과 단계별 GPT 검토 후 영어 프롬프트 쌍을 제공합니다. 이미지·영상 생성은 사용자가 외부 도구에서 수행합니다.

- **현재 프로그램:** [prompt-harness/README.md](prompt-harness/README.md)
- **새 예시 선택 기능:** [예시 4개 생성 → 하나 선택 → 상세 보강](prompt-harness/docs/four-examples.md)
- **최종 보고서:** [final-report.md](final-report.md)
- **구조와 역할:** [현재 아키텍처](prompt-harness/docs/architecture.md), [API 워크플로우](prompt-harness/docs/prompt-api-workflow.md)
- **검토와 검증 범위:** [최종 보고서 검토 기록](docs/final-report-review.md)
- **중간 보고서:** [mid-report-v2.md](mid-report-v2.md) — 에이전트 설계·기본 연결까지의 중간 시점 기록

다른 Windows PC에서는 **시작 메뉴에서 일반 PowerShell 또는 Windows Terminal을 열고** 실행하세요. 관리자 권한은 필요하지 않습니다. Python 3.12로 `prompt-harness/`에 가상환경과 서버 전용 `.env`를 만든 뒤 아래 명령으로 시작합니다. 다운로드·설정·재시작 순서는 [일반 사용자 환경 실행 안내](prompt-harness/README.md#일반-사용자-환경에서-실행)를 따릅니다.

```powershell
Set-Location .\prompt-harness
.\.venv\Scripts\python.exe -B -X utf8 app.py --port 8766
```

첫 명령은 내려받은 저장소의 최상위 폴더에서 실행합니다. PowerShell 창을 켜 둔 상태로 `http://127.0.0.1:8766/harness`에 접속하세요. Codex 등 도구의 제한된 터미널에서 실행하면 localhost가 열려도 외부 GPT 연결이 차단될 수 있습니다. GitHub 다운로드만으로 실행 권한이나 API 키가 다른 PC로 복사되지는 않습니다. 텍스트 GPT API 사용에는 비용이 발생할 수 있습니다.

2026-12-05 최신화에는 GPT 예시 4개 생성, 단일 예시 선택, 원래 주제와 선택한 방향을 함께 보존하는 상세 보강을 추가했습니다. 새 작업은 정상 7회, 조건부 수리 포함 최대 8회의 텍스트 API 호출을 사용합니다. 예시 선택과 두 완성안의 의도 승인은 별개이며, 선택하지 않은 예시는 후속 보강에 넣지 않습니다. 기존 계약6 작업의 승인 규칙과 정상6회/최대7회는 유지합니다. 검증 범위는 [새 기능 안내](prompt-harness/docs/four-examples.md#검증-범위)에 기록하며, 기존 최종 보고서는 앞선 버전의 기록으로 보존합니다.

현재 실행 경로는 `prompt-harness/app.py`입니다. 스토리보드·FFmpeg 코드, 이전 전용 테스트·설정·설계·스킬은 현재 트리에서 정리했습니다. 이전 구현은 [정리 전 커밋](https://github.com/praksb2428-maker/Multi-Agent-Based-Video-Generation-Project/tree/80c577a25a132c519d8eef4d8b0bd339b6ed497c)에서 확인할 수 있습니다.

제출 자료인 [제안서 원본](Video_Production_Project.md), [참고 프로젝트 분석](Video%20Production%20Agent%20Reference%20Project.md), [2026-11-16 중간 기록](docs/mid-report-20261116/mid-report.md), [당시 개발 하네스 과제 보고서](docs/course-harness-report.md)의 텍스트는 보존했습니다. 사용자 요청에 따라 이미지 파일은 공개 저장소에서 제외합니다. 과거 보고서의 기능·명령은 당시 기록이며 현재 실행 안내와 구분합니다. 실제 키·개인 실행 결과·로컬 환경은 업로드하지 않습니다.
