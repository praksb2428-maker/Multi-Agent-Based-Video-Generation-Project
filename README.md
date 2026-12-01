# 이미지·영상 프롬프트 엔지니어링 프로젝트

주제 하나로 포지티브·네거티브 완성안을 함께 작성하고, 사용자 승인과 단계별 GPT 검토 후 영어 프롬프트 쌍을 제공하는 로컬 하네스입니다. 이미지·영상 생성은 사용자가 외부 도구에서 수행합니다.

- **현재 프로그램:** [prompt-harness/README.md](prompt-harness/README.md)
- **최종 보고서:** [final-report.md](final-report.md)
- **구조와 역할:** [현재 아키텍처](prompt-harness/docs/architecture.md), [API 워크플로우](prompt-harness/docs/prompt-api-workflow.md)
- **검토와 검증 범위:** [최종 보고서 검토 기록](docs/final-report-review.md)
- **중간 보고서:** [mid-report-v2.md](mid-report-v2.md) — 에이전트 설계·기본 연결까지의 중간 시점 기록

Python 3.12로 `prompt-harness/`에 가상환경과 서버 전용 `.env`를 만든 뒤 `app.py --port 8766`을 실행합니다. 자세한 명령은 현재 프로그램 안내를 참고하세요. 텍스트 GPT API 사용에는 비용이 발생할 수 있습니다.

루트의 `storyboard_web.py`, `src/storyboard_*`, 관련 web/tests와 과거 설계 문서는 이전 스토리보드·로컬 MP4 실험의 보존본입니다. [당시 실행 안내](docs/storyboard-runtime-20261124.md) · [제안서 원본](Video_Production_Project.md). 현재 프로그램과 별도 폴더이며, 동시에 같은 포트를 사용하지 마세요. 실제 키·개인 실행 결과와 환경은 업로드하지 않습니다.
