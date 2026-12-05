# 이미지·영상 프롬프트 엔지니어링 프로젝트

주제 하나로 포지티브·네거티브 완성안을 함께 작성하고, 사용자 승인과 단계별 GPT 검토 후 영어 프롬프트 쌍을 제공하는 로컬 하네스입니다. 이미지·영상 생성은 사용자가 외부 도구에서 수행합니다.

- **현재 프로그램:** [prompt-harness/README.md](prompt-harness/README.md)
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

2026-12-02 최신화에는 TXT3종의 분야별 참조, 포지티브·네거티브 상세 묘사, 승인 후 의미 보존 지침, 네트워크 연결 거부 진단과 영어 출력 진행 안내를 포함합니다. 실제 GPT의 제한된 연결 성공과 미검증 품질 항목은 최종 보고서에서 구분합니다.

현재 실행 경로는 `prompt-harness/app.py`입니다. 스토리보드·FFmpeg 코드, 이전 전용 테스트·설정·설계·스킬은 현재 트리에서 정리했습니다. 이전 구현은 [정리 전 커밋](https://github.com/praksb2428-maker/Multi-Agent-Based-Video-Generation-Project/tree/80c577a25a132c519d8eef4d8b0bd339b6ed497c)에서 확인할 수 있습니다.

제출 자료인 [제안서 원본](Video_Production_Project.md), [참고 프로젝트 분석](Video%20Production%20Agent%20Reference%20Project.md), [2026-11-16 중간 기록](docs/mid-report-20261116/mid-report.md), [당시 개발 하네스 과제 보고서](docs/course-harness-report.md)와 관련 이미지는 보존했습니다. 과거 보고서의 기능·명령은 당시 기록이며 현재 실행 안내와 구분합니다. 실제 키·개인 실행 결과·로컬 환경은 업로드하지 않습니다.
