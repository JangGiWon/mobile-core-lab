# Mobile Core Lab · 첫 번째 S13 실습

MME와 EIR이 실제 TCP 연결로 주고받은 Diameter 메시지를 브라우저에서 단계별로 살펴보는 이동통신 코어망 실습입니다.

[설계 원칙](DESIGN.md) · [개발 지침](AGENTS.md)

기기 A와 B를 조회해 보세요. 두 응답 모두 Result-Code가 2001인데 왜 한쪽만 금지일까요?
ECA에서 Equipment-Status를 비교해 보세요. 메시지 버튼을 누르면 자동 재생이 멈추고 선택한 기록을 자세히 볼 수 있습니다.

## 실행

Python 3.12 기준입니다. 외부 패키지, DB, 사용자 설정이 필요 없습니다.
Windows에서는 압축을 풀고 start.cmd를 실행하세요. 다른 환경에서는 python3 lab.py를 실행합니다.
브라우저가 열리지 않으면 http://127.0.0.1:8080/ 으로 접속하세요. 종료는 터미널에서 Ctrl+C입니다.
로컬에서는 MME와 웹 서버가 한 프로세스에서 동작하고 EIR은 별도 프로세스로 실행됩니다. EIR은 로컬 임시 포트를 사용합니다.

컨테이너 환경은 docker compose up --build 로 시작하고 docker compose down 으로 정리합니다.
Compose에서는 EIR의 내부 포트 3868을 사용합니다. 웹 포트만 로컬에 공개합니다.
테스트는 python -m unittest 로 실행합니다.

## 범위

매 조회마다 TCP 연결을 열고 CER, CEA, ECR, ECA를 교환한 뒤 닫습니다. 화면은 완료된 실제 통신의 느린 재생입니다.
가상 단말 세 대만 지원합니다. 조회 결과가 실제 망의 접속 결정을 대신하지 않습니다.
교육용 제한 구현으로 TLS, 전체 AVP 검증, 중복 AVP, 오류 응답, 연결 유지와 종료 절차, 실제 이동통신망 연동을 지원하지 않습니다. 격리된 로컬 실습 전용입니다.

메시지 구조 확인에 사용한 공개 규격

- [RFC 6733](https://www.rfc-editor.org/rfc/rfc6733.html) §§3–5
- [3GPP TS 29.272 Release 14](https://www.etsi.org/deliver/etsi_ts/129200_129299/129272/14.08.00_60/ts_129272v140800p.pdf) §§7.2.19–20, 7.3
