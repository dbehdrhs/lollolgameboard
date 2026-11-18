# 롤롤FC 서비스 전환 로드맵

## 목표

현재 로컬 MVP의 영상 분석·2D 작전판·3D 표시·예상 보간 기능을 유지하면서, 여러 팀과 사용자가 안전하게 경기 영상을 업로드하고 분석 결과를 저장·공유하는 서비스로 확장한다.

서비스 전환의 우선순위는 다음과 같다.

1. 실제 기록과 예상 보간을 절대 섞지 않는 분석 데이터 구조
2. 영상 원본과 분석 결과의 안전한 분리 보관
3. 긴 영상 업로드·변환·썸네일 작업의 비동기 처리
4. 팀·경기·권한 단위의 접근 제어
5. 자동 추적보다 검증 가능한 수동 분석 결과를 우선 제공

## 현재 MVP와 서비스 경계

현재 로컬 앱은 브라우저의 `localStorage`와 로컬 파일을 사용한다. 서비스 전환 시 브라우저 저장은 임시 캐시로만 사용하고, 정식 데이터는 서버 API와 데이터베이스에 저장한다.

| 현재 기능 | 서비스 전환 대상 |
| --- | --- |
| 로컬 MP4 재생 | 객체 스토리지의 원본·변환 영상과 서명 URL |
| JSON 내보내기 | 경기 분석 버전과 서버 백업/export |
| 쿼터별 위치 기록 | 경기·쿼터·영상 소스·분석 세션 데이터 |
| 카메라 범위 | 영상 소스별 시간 기록 |
| 실제/예상 위치 | 관측값과 보간 결과를 별도 상태로 저장 |
| 작전판 | 분석 결과에서 분리된 tactic revision |
| localStorage 자동 저장 | API 저장 + 오프라인 임시 캐시 |

## 권장 서비스 구조

```text
웹 앱
  ├─ 인증·팀·경기 API
  ├─ 영상 업로드/YouTube intake API
  ├─ 분석 데이터 API
  └─ 작전판·공유 API
          │
          ├─ 관계형 DB: 팀, 경기, 영상 소스, 분석, 권한, 버전
          ├─ 객체 스토리지: 원본 영상, 변환 영상, 썸네일, JSON export
          └─ 작업 큐: 다운로드, 트랜스코딩, 썸네일, 추적 후보 생성
```

초기 서비스에서는 별도 마이크로서비스보다 하나의 API 서버와 작업 워커를 권장한다. 영상 파일과 분석 데이터의 수명·권한·백업 정책이 다르므로 저장소만 분리한다.

## 핵심 도메인 모델

```text
Organization/Team
  └─ Membership(user, role)
       └─ Match
           ├─ Quarter
           │   └─ VideoSource(angle, storageKey, sync)
           ├─ AnalysisSession(version, analyst, status)
           │   ├─ Observation(sourceId, matchTime, sourceTime, positions)
           │   ├─ CameraObservation(sourceId, matchTime, range)
           │   └─ InterpolationRun(parameters, status)
           └─ TacticRevision(anchor, positions, arrows)
```

위치 항목은 최소한 다음 상태를 가진다.

- `observed`: 영상에서 실제로 확인해 기록한 위치
- `interpolated`: 앞뒤 observed 위치로 계산한 예상 위치
- `unobserved`: 근거가 없어 표시하지 않는 상태
- `sourceId`, `matchTime`, `sourceTime`: 출처와 동기화 근거
- `heading`, `gaze`, `speed`: 방향·시야·속도와 계산 방식

보간 결과는 원본 관측값을 덮어쓰지 않고 매개변수와 생성 시점을 가진 별도 결과로 저장한다. 분석자가 새 실제 위치를 기록하면 해당 구간의 보간 결과는 다시 계산한다.

## API 1차 범위

```text
POST   /api/teams
GET    /api/teams/:teamId/matches
POST   /api/teams/:teamId/matches
POST   /api/matches/:matchId/sources
POST   /api/sources/:sourceId/intake          # 파일 또는 YouTube URL
GET    /api/matches/:matchId/analysis
PUT    /api/analysis/:analysisId/observations/:id
POST   /api/analysis/:analysisId/interpolate
POST   /api/analysis/:analysisId/tactics
GET    /api/tactics/:tacticId/revisions/:revisionId
```

모든 변경 API는 `analysisVersion` 또는 `revisionId`를 받아 동시 편집으로 인한 덮어쓰기를 막는다. 응답에는 `observed`와 `interpolated`를 명시해 클라이언트가 시각적으로 구분할 수 있게 한다.

## 영상 처리 흐름

1. 사용자가 MP4 업로드 또는 허용된 YouTube URL을 등록한다.
2. 서버가 URL·파일 검증과 팀 권한을 확인한다.
3. 원본은 private 객체 저장소에 저장한다.
4. 워커가 메타데이터, 스트리밍용 변환본, 썸네일을 생성한다.
5. 처리 완료 후에만 분석 화면에서 영상을 연다.
6. 분석 결과는 원본 파일과 별도 저장한다.

다운로드·트랜스코딩은 요청 HTTP 응답 안에서 실행하지 않는다. 실패·재시도·취소·진행률을 작업 상태로 관리한다.

## 정확성 기준

- 실제 영상에서 확인한 좌표와 예상 보간 좌표를 색상·라벨·API 상태로 모두 구분한다.
- 앞뒤 실제 기록이 없는 구간을 자동으로 채우지 않는다.
- 자동 추적 후보는 `proposal`로 저장하고, 분석자 확인 전에는 실제 기록으로 승격하지 않는다.
- 선수 ID가 바뀌거나 시야가 끊긴 경우 보간하지 않고 검토 필요 상태를 표시한다.
- 속도는 경기장 보정 전에는 정규화 단위로 표시하고, 필드 크기 확인 후에만 m/s·km/h로 변환한다.
- 분석 결과에는 영상 소스·프레임 시각·분석자·수정 시각을 남긴다.

## 권한과 보안

- 팀 관리자, 분석자, 열람자 역할을 분리한다.
- 영상 원본과 분석 결과 모두 팀 단위 권한을 적용한다.
- 원본 영상 URL은 공개 URL로 만들지 않고 만료되는 서명 URL을 사용한다.
- YouTube URL과 다운로드 이력은 감사 로그에 남긴다.
- 업로드 용량·길이·확장자·MIME을 서버에서 재검증한다.
- 분석 JSON은 schema validation을 거친 뒤 저장한다.
- 팀 탈퇴·경기 삭제·보존 기간 만료 정책을 명시한다.

## 단계별 실행 순서

### 1단계: 현재 MVP 서비스화 준비

- localStorage schema와 서버 schema를 분리한다.
- `sources + observations + camera observations` 호환 계층을 완성한다.
- 분석 결과 JSON의 버전·마이그레이션을 고정한다.
- 실제/예상/미관측 상태를 테스트에 추가한다.

### 2단계: 단일 팀 비공개 베타

- 로그인과 팀 생성
- 경기 생성과 MP4 업로드
- 서버 저장·재생·분석 결과 저장
- 작전판 공유 링크는 팀 구성원만 접근
- 작업 큐와 처리 실패 화면

### 3단계: 다중 각도·YouTube intake

- 동일 쿼터 여러 소스 등록
- 공통 경기 시각 동기화
- YouTube 다운로드 이력과 재시도
- 각도 비교 재생

### 4단계: 검증 보조 자동화

- 자동 추적 후보 생성
- 분석자가 승인한 좌표만 observed로 승격
- 보간 구간 품질 검사와 수정 이력
- 팀별 분석 템플릿과 리포트

## 서비스 출시 전 완료 기준

- 사용자와 팀이 분리되고 다른 팀 영상이 조회되지 않는다.
- 영상 처리 실패가 분석 데이터 손실로 이어지지 않는다.
- 새로 고침·다른 기기에서도 분석 버전을 복원한다.
- 실제 기록·예상 보간·미관측 상태가 화면과 API에서 일치한다.
- 원본 영상 삭제와 분석 결과 export가 검증된다.
- 자동 추적 정확도를 검증하기 전에는 제품 문구에서 성공을 주장하지 않는다.

## 이번 프로젝트에서 바로 이어갈 개발 작업

1. 현재 JSON 모델을 `videoSources`, `observations`, `cameraObservations`로 읽는 호환 계층 작성
2. 분석 데이터의 실제/예상/미관측 상태를 명시하는 schema test 추가
3. 로컬 API를 서비스 API와 같은 request/response 형태로 정리
4. 파일 저장 경로와 분석 데이터 저장 경로를 분리
5. 인증·외부 배포 전에 단일 팀 로컬 API로 데이터 흐름을 검증
