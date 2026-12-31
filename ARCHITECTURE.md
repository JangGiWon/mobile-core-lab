# 아키텍처와 설계 결정

2026-12-31, 커밋 `6a05299`를 분석하고 로드맵 1단계의 변경을 반영했다. 목적과 기능 선택 기준은 [DESIGN.md](DESIGN.md), 할 일은 [ROADMAP.md](ROADMAP.md)에 있다.

## 현재 구조

```text
브라우저 ── HTTP :8080 ──> lab.py (웹 서버 + MME) ── Diameter/TCP ──> lab.py (EIR)
index.html                 diameter.exchange()                       EIR.handle()
```

| 파일 | 역할 |
| --- | --- |
| `diameter.py` | AVP와 헤더 인코딩·디코딩, MME 쪽 메시지 교환, 단말 데이터 |
| `lab.py` | EIR 서버, 웹 서버, 로컬과 컨테이너 실행 |
| `index.html` | 학습 화면과 기록 재생 |
| `test_lab.py` | HTTP에서 EIR까지의 통합 테스트 |

`POST /run/N` 요청마다 TCP 연결을 하나 열어 CER/CEA와 ECR/ECA를 교환한다. 네 메시지를 JSON 배열로 한 번에 돌려주면 브라우저가 천천히 재생한다. 저장하는 상태는 없다.

지금 범위에는 맞는 구조다. 장비가 실제로 별도 프로세스이고, 로컬과 컨테이너가 같은 코드를 쓰며, 화면의 값은 송수신한 바이트에서 나온다.

## 확장할 때 막히는 곳

| 위치 | 제약 | 풀어야 할 때 |
| --- | --- | --- |
| `diameter.avp()` | 코드가 1400 이상이면 3GPP AVP로 본다. S6a가 쓰는 Supported-Features(628)는 3GPP AVP인데 Vendor-Id 없이 인코딩된다. | S6a 추가 |
| `diameter.fields()` | 타입을 코드 목록으로 정하고 Vendor-Id를 보지 않는다. 모르는 AVP는 예외가 되고 같은 AVP가 반복되면 마지막 값만 남는다. | S13 보완 |
| `diameter.exchange()` | 송신자 이름, 메시지 순서, S13 본문이 한 함수에 있다. | 두 번째 인터페이스 추가 |
| `/run/N` | 교환이 모두 끝나야 응답한다. 중간에 실패하면 그때까지의 메시지도 사라진다. | 오류 실습 |
| 요청마다 새 연결 | DWR/DWA, DPR/DPA, 장비 상태를 보여줄 수 없다. | 연결 관리 실습 |

## 규격 적합성

[RFC 6733](https://www.rfc-editor.org/rfc/rfc6733.html)과 [3GPP TS 29.272 V14.8.0](https://www.etsi.org/deliver/etsi_ts/129200_129299/129272/14.08.00_60/ts_129272v140800p.pdf)의 해당 조항을 코드와 대조하고, 표에 "재현"이라고 적은 것은 로컬 EIR에 메시지를 보내 확인했다.

### 맞는 부분

정상 흐름에서 보내는 메시지 기준이다. 받은 메시지의 검증은 아래 차이 표에서 다룬다.

- 명령 코드 257과 324, Application-Id 16777252, ECR/ECA의 R·P 플래그, 길이와 4바이트 패딩
- 보내는 ECR의 필수 AVP와 Auth-Session-State 1(NO_STATE_MAINTAINED): TS 29.272 §7.1.4, §7.2.19. 같은 조항이 금지한 Authorization-Lifetime과 Session-Timeout은 보내지 않는다
- Terminal-Information, IMEI, Equipment-Status의 M·V 플래그와 3GPP Vendor-Id
- Hop-by-Hop, End-to-End, Session-Id 일치 확인

### 차이

| 항목 | 규격 | 현재 동작 | 판단 |
| --- | --- | --- | --- |
| 전송 계층 | S13은 SCTP를 쓴다. TS 29.272 §7.1.5 | TCP만 지원 | 의도한 차이로 두고 화면과 문서에 알린다 |
| 보안 | TLS, DTLS, IPsec 중 하나 없이 쓰지 않는다. RFC 6733 §13 | 평문 | 격리된 실습의 의도한 차이 |
| CER/CEA의 Supported-Vendor-Id | 10415를 넣는다. TS 29.272 §7.1.7 | 보내지 않음. 받으면 연결을 닫음(재현) | 수정 |
| CER/CEA의 최상위 Vendor-Id | 장비 제조사를 나타낸다. TS 29.272 §7.1.7. 0은 이 필드를 무시하라는 예약 값이다. RFC 6733 §5.3.3 | 0을 보냄 | 할당받은 제조사 번호가 없는 실습의 의도한 차이. VSAI 안의 10415와 역할이 다르다 |
| 필수 AVP 누락과 잘못된 값 | Result-Code와 Failed-AVP로 오류를 알린다. RFC 6733 §7 | Auth-Session-State, Origin-Host, Origin-Realm, Destination-Realm이 없어도 2001로 답하고 Auth-Session-State 0도 받는다(재현) | 수정 |
| ECA의 단말 상태 확인 | MME는 결과 코드와 단말 상태를 확인한다. TS 29.272 §6.2.1.2 | Equipment-Status가 없거나 3이어도 정상으로 처리한다(재현) | 수정. 접속 정책 결정은 계속 범위 밖이다 |
| 등록되지 않은 IMEI | Experimental-Result 5422로 답하고 Result-Code는 넣지 않는다. TS 29.272 §6.2.1.3, §7.4.3 | 답 없이 연결을 닫음(재현) | 수정. MME도 Result-Code가 없는 응답을 읽어야 한다 |
| 모르는 AVP | M 비트가 있으면 5001과 Failed-AVP로 답한다. 없으면 무시할 수 있다. RFC 6733 §4.1, §7 | 둘 다 연결을 닫음(재현) | 수정 |
| 공통 애플리케이션 없음 | CEA에 5010을 넣어 답한다. RFC 6733 §5.3 | 답 없이 연결을 닫음(재현) | 수정 |
| 여러 애플리케이션을 알리는 CER | 교집합으로 판단하고 VSAI 안의 Vendor-Id는 판단에 쓰지 않는다. RFC 6733 §5.3 | 마지막 VSAI만 비교. S13 뒤에 S6a가 오면 거부(재현) | 수정 |
| ECR/ECA의 VSAI | 받으면 무시한다. TS 29.272 §7.1.6 | 내부를 해석하므로 Acct-Application-Id가 들어 있으면 답 없이 연결을 닫음(재현) | 수정 |
| 헤더의 예약 비트 | 수신자는 무시한다. RFC 6733 §3 | 플래그 바이트 전체를 비교해 거부 | 수정 |
| 재전송 요청의 T 비트 | 장애 뒤 다시 보내는 요청에 설정한다. RFC 6733 §3 | T 비트가 있는 ECR을 받으면 답 없이 연결을 닫음(재현) | 연결과 장애 실습 때 구현 |
| E 비트 응답 | 프로토콜 오류를 알리는 응답이다. RFC 6733 §3, §7.2 | 예상하지 못한 명령으로 처리 | 연결과 장애 실습 때 구현 |
| DWR, DPR | 연결 감시와 종료 절차. RFC 6733 §5.4, §5.5 | 답 없이 연결을 닫음(재현) | 연결 유지 실습 때 구현 |

Equipment-Status의 규격 이름은 WHITELISTED, BLACKLISTED, GREYLISTED다(TS 29.272 §7.3.51). 화면의 허용, 금지, 관찰 대상은 학습용 번역이다. 접속 여부는 MME가 결과 코드와 단말 상태를 보고 결정한다(§6.2.1.2).

## 화면

브라우저에서 기기 A, B, C를 조회했다. 결과는 각각 허용, 금지, 관찰 대상이고 기록 다시 보기는 새 요청을 만들지 않았다. 375px 너비에서도 가로로 넘치지 않는다.

1. 기기를 바꾸면 이전 결과가 지워진다. A와 B의 ECA를 비교하는 것이 첫 실습의 질문인데 나란히 볼 수 없다.
2. 기기 이름에 "분실 신고"처럼 답이 들어 있어 예상할 기회가 없다.
3. MME, EIR, AVP, Diameter, CER 등의 약어를 풀어 쓰지 않는다. AGENTS.md의 기준에 어긋난다.
4. 상태가 금지여도 조회 성공과 같은 초록색 한 줄로 나온다.
5. ECA에서 볼 두 필드가 JSON 여섯 줄에 섞여 있다.
6. 자동 재생을 멈추는 버튼이 없다. 메시지를 누르면 멈추지만 화면에는 그 설명이 없다.
7. 선택한 메시지를 색으로만 표시한다. `aria-pressed` 같은 상태가 없다.
8. 로컬에서 EIR이 꺼지면 이 PC에서는 22.4초 뒤에야 오류가 나온다.

## 실행 환경과 성능

Windows 11, Python 3.12.4, Podman 6.1에서 측정했다.

| 항목 | 값 |
| --- | --- |
| 메시지 네 개 교환, 루프백 200회 | 중앙값 0.67ms, p95 15.63ms |
| 로컬 메모리(Working Set) | MME와 웹 24.3MB, EIR 22.1MB |
| 컨테이너 메모리 | MME와 웹 14.0MB, EIR 13.4MB |
| 이미지 크기 | 51.3MB |
| 응답 JSON | 약 3.4KB |

지금 규모에서 성능을 위해 고칠 것은 없다. 메모리는 장비 프로세스 수에 비례해 늘어난다.

- Podman 컨테이너 두 개와 podman-compose로 기기 세 대를 조회했다. Docker는 이 PC에 없어 GitHub Actions에서 확인한다.
- SIGTERM을 받으면 Ctrl+C와 같은 경로로 종료한다. 컨테이너 하나의 종료 시간이 10초에서 약 0.5초로 줄었다.
- 부모 프로세스가 강제 종료되어도 EIR이 2초 안에 끝난다. 연결이 열려 있으면 최대 4초 남던 문제를 고쳤다.
- Windows에서는 주소 재사용을 끈다. 켜 두면 실습 두 개가 같은 포트를 함께 열어 어느 쪽에 접속하는지 알 수 없다.
- 8080을 쓸 수 없으면 그 포트에서 실습이 응답하는지 확인한다. 실습이면 그 화면을 열고, 아니면 빈 포트로 시작한다. 빈 포트로 시작한 실습은 찾지 않으므로 이때 다시 실행하면 독립된 실습이 하나 더 열린다. 컨테이너는 포트를 바꾸지 않는다.
- 수신 제한 시간은 `recv` 한 번마다 적용된다. 상대가 몇 초마다 1바이트씩 보내면 메시지 하나를 오래 기다릴 수 있다. 격리된 실습이므로 전체 제한 시간은 두지 않았다.

## 테스트

테스트 아홉 개가 약 9초에 끝난다. 정상 흐름, 분할 수신, 잘못된 길이, 끊기거나 응답하지 않는 상대, 실제 자식 프로세스의 종료, 중복 실행과 포트 충돌을 확인한다. GitHub Actions는 Ubuntu와 Windows에서 테스트하고 Docker Compose로 기기 세 대를 조회한다. 모르는 AVP와 오류 응답 테스트는 로드맵 2단계에서 추가한다. Windows 콘솔의 Ctrl+C는 자동으로 확인하지 않는다.

## 설계 결정

### 1. Python 표준 라이브러리를 유지한다 (채택)

설치 없이 실행되고 코드가 짧다. 대신 AVP 처리를 직접 관리해야 한다. MIT 라이선스의 [python-diameter](https://github.com/mensonen/diameter)를 쓰면 처리 범위는 넓어지지만 설치 단계가 생기고, 학습자가 바이트 구성을 코드에서 따라가기 어려워진다.

재검토 조건: 표준 라이브러리에 없는 HTTP/2가 필요한 5G 서비스 기반 인터페이스, ASN.1 PER이 필요한 S1AP/NGAP를 추가할 때.

### 2. S13을 TCP로 전송한다 (채택)

Windows와 macOS의 Python은 기본 상태로 SCTP를 쓸 수 없다. TCP를 쓰면 어디서나 설정 없이 실행된다. Diameter 메시지 구조는 같지만 실제 S13의 멀티호밍과 스트림은 배울 수 없다. RFC 6733 §2.1은 TCP를 허용해도 S13 규격은 SCTP를 요구하므로 화면과 README에 차이를 적는다.

재검토 조건: Linux 컨테이너 전용 SCTP 실습을 만들 때.

### 3. 장비마다 프로세스를 나누고 코드는 함께 둔다 (채택)

장비 경계가 실제 망과 같고 장애를 따로 만들 수 있다. 장비당 약 13~24MB가 든다. 웹 서버와 MME는 지금처럼 합쳐 둔다. MME가 스스로 시작하는 절차나 두 번째 MME가 필요해지면 나눈다.

### 4. AVP 정의는 표 하나로 옮긴다 (제안)

`(vendor, code) → 이름, 타입, M 플래그` 표로 이름, 타입, Vendor-Id를 함께 정한다. 지금은 세 곳에 나뉘어 있다. 장비 플러그인, 메시지 클래스 계층, 사전 파일 형식은 만들지 않는다. 표를 쓰면 모르는 AVP를 구분해 처리할 수 있고 S6a의 628도 표현할 수 있다.

### 5. 인터페이스가 두 개가 될 때 파일을 나눈다 (제안)

S6a를 추가할 때 공통 Diameter 코드와 인터페이스별 메시지를 나눈다. 사례가 하나뿐인 지금 공통 구조를 만들면 S13에 맞춘 추상화가 된다. 대신 그때 `exchange()`를 고쳐야 한다.

### 6. 실시간 이벤트는 연결 유지 실습에서 도입한다 (제안)

교환이 1ms 안팎이라 지금은 실시간으로 보내도 학습자가 구분할 수 없다. 연결 유지, 타이머, 장애를 다룰 때 표준 라이브러리로 만들 수 있는 Server-Sent Events를 쓴다. WebSocket은 양방향 전송이 필요할 때 검토한다. 그 전에 실패한 교환에서도 주고받은 메시지를 돌려주도록 응답을 바꾼다.

## 참고할 오픈소스

라이선스는 2026-12-31에 GitHub에서 확인했다. 아이디어만 참고하고 소스는 옮기지 않는다. 프로젝트를 설치해 실행해 보지는 않았다.

| 프로젝트 | 라이선스 | 참고할 점 |
| --- | --- | --- |
| [freeDiameter](https://github.com/freeDiameter/freeDiameter) | BSD | RFC 6733 구현 범위, 상호 연동 시험 상대 |
| [python-diameter](https://github.com/mensonen/diameter) | MIT | Python에서 AVP와 메시지를 정의하는 방식 |
| [Open5GS](https://github.com/open5gs/open5gs) | AGPL-3.0 | EPC와 5GC의 장비 구성 |
| [PyHSS](https://github.com/pyhss/pyhss) | AGPL-3.0 | HSS와 EIR이 다루는 절차의 범위 |
| [free5GC](https://github.com/free5gc/free5gc) | Apache-2.0 | 5G 서비스 기반 구조 |
| [UERANSIM](https://github.com/aligungr/UERANSIM) | AGPL-3.0 | 단말과 기지국 시뮬레이션의 범위 |
| [5g-network-simulator](https://github.com/roastedbeans/5g-network-simulator) | 표시 없음 | 브라우저에서 절차를 보여주는 방식. 라이선스가 없으므로 코드를 쓰지 않는다 |
