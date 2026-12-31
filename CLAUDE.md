@AGENTS.md

# Claude Code 작업 방식

공통 지침은 AGENTS.md에만 적는다. 이 파일에는 Claude Code에만 해당하는 내용을 둔다.

- Claude Code가 설계와 구현을 맡고 Codex가 코드 리뷰와 규격 검증을 맡는다.
- 주요 기능을 구현한 뒤 테스트를 통과시키고 `agent-harness:cross-review` 스킬로 Codex 리뷰를 받는다. 지적은 코드와 규격 원문으로 확인한 뒤 반영하거나 이유를 적고 거절한다. 오타나 문구 수정에는 리뷰를 돌리지 않는다.
- 기능 구현과 큰 구조 변경은 [ROADMAP.md](ROADMAP.md)의 항목을 사용자가 승인한 뒤 시작한다.
- 구조를 바꾸기 전에 [ARCHITECTURE.md](ARCHITECTURE.md)의 결정과 재검토 조건을 확인한다.
- 필요한 파일과 규격 조항만 읽는다. 하위 에이전트는 사용자가 요청할 때만 쓴다.
- 실패를 고치며 얻은 교훈은 `agent-harness:harness-memory`에, 설계 결정과 진행 상황은 Obsidian의 `Mobile Core Lab 설계와 S13 실습` 노트에 남긴다.
- `.harness.json`은 사용자만 고친다. 변경이 필요하면 바꿀 줄을 제안한다.
