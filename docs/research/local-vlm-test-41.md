# #41 결정 2: 로컬 영상 이해 AI 작은 시험 (Qwen2.5-VL-7B, llama.cpp)

- 사용자 승인: 12-03 21:21Z '2 승인'. PM 지시: #41 인계 댓글(12-03 21:29Z).
- 목적: 무료·로컬 영상 이해 AI가 '공을 가진 팀'과 '이 순간의 동작'을 얼마나 맞히는지, #39 규칙 기반 결과를 거를 수 있는지 작게 본다. 사람 검수를 대신한다고 주장하지 않는다.
- 이 PC에서만 실행한다. 클라우드·유료 서비스는 쓰지 않는다. 실행 중 외부 요청은 0이어야 한다.

## 1. 시험 규칙 (실행 전에 고정, 12-03)
### 1.1 장면 20개
- 출처: #39 사용자 확인 E1 항목(`docs/research/events-39-check-items.json`, 결과 `E1:ooxoooxoo?ooo?xxxxoxooooooooxoxooooxoooo`). 이 항목들은 뽑을 때 holdout ±10초와 보호 구간(300–310초, 600–610초)을 이미 뺐다.
- 고르는 규칙(시드 4141, `random.Random(4141).sample`, 아래 순서로 한 번씩):
  - 슛 후보: '맞음' 6개 전부, '아님' 3개 전부
  - 패스: '아님' 1개 전부, '맞음' 12개 중 5개
  - 공 뺏김: '맞음' 6개 중 3개, '아님' 6개 중 2개
  - '모르겠음'은 쓰지 않는다.
- 결과(항목 id): 슛 5, 12, 33, 34, 37, 40(맞음) · 18, 29, 36(아님) / 패스 3(아님) · 6, 19, 21, 27, 32(맞음) / 뺏김 9, 11, 26(맞음) · 7, 16(아님)

### 1.2 넣는 것
- 이벤트 시각 t의 앞뒤 프레임 5장: t−1.2, t−0.6, t, t+0.6, t+1.2초(원본 1280×720, `scripts/analysis_probe.py characterize`로 뽑은 JPEG).
- 질문(고정, 모든 장면 같음):

```
These are 5 frames, 0.6 s apart, from an amateur soccer match filmed by one wide camera.
Team colors: team PINK = pink or red shirts/bibs. Team WHITE = white shirts. Goalkeepers may wear other colors.
Look at the ball and the players nearest to it, mainly in the middle frame (frame 3).
Answer with one JSON object only:
{"ball_visible": true|false, "team": "pink"|"white"|"unknown", "action": "pass"|"shot"|"dribble"|"tackle"|"other"}
team = the team that has the ball at frame 3. action = what the ball holder does around frame 3:
pass = kicks the ball to a teammate, shot = kicks toward the goal, dribble = keeps the ball while moving,
tackle = a player from the other team takes the ball away, other = none of these (ball out, restart, unclear).
```

- 설정: 온도 0, 최대 출력 64토큰, 같은 질문을 한 번만 묻는다(다시 묻기·고르기 없음).

### 1.3 채점 (E1에서 정답을 만드는 법)
- **'맞음' 항목(14개):** 정답 동작 = 패스 → pass, 슛 후보 → shot, 공 뺏김 → tackle. 정답 팀 = 이벤트 팀(team1 → pink, team2 → white). 뺏김의 팀은 '가져간 팀'이다.
  - 동작 맞힘, 팀 맞힘을 따로 센다. 팀은 'unknown'이면 틀림으로 센다.
- **'아님' 항목(6개):** 정답 동작을 모른다. AI가 #39 주장과 **다른 동작**을 말하면 '거름'으로 센다(규칙의 틀린 이벤트를 AI가 걸러냈는가).
- **#39 규칙과 비교:** 이 20개에서 #39 규칙의 정밀도는 14/20이다(뽑기 비율로 정해진 값). AI를 '확인 필터'로 쓰면(AI 동작 = 규칙 동작일 때만 남김) 정밀도와 남는 수를 함께 적는다.
- 재는 것: 장면당 시간(모델 불러오기 제외·포함), GPU 메모리(llama.cpp 기록), 프로세스 최대 메모리.

### 1.4 판단 기준 (미리 정함)
- '보조로 쓸 만함': '맞음' 동작 맞힘 10/14 이상이고, 필터로 썼을 때 정밀도가 0.85 이상이면서 '맞음'을 절반 넘게 남긴다.
- 그보다 낮으면 '지금은 쓰지 않음'으로 적는다. 20개라 구간이 넓다는 것을 함께 적는다.

## 2. 설치 (사용자 승인 범위)
- 위치: `C:\lollolfc-ai\` (한글 경로 피함). 프로젝트 폴더에는 넣지 않는다.
- llama.cpp: 공식 GitHub 릴리스 `b12556`(2026-11-19, 2주 넘은 빌드로 고정), Windows Vulkan x64. MIT.
- 모델: Hugging Face `ggml-org/Qwen2.5-VL-7B-Instruct-GGUF`(llama.cpp 관리 조직, Qwen 공식 GGUF는 없음) 리비전 `508edd0afaa66bb9e9f40587acc2184f02daf1f6`. Apache-2.0. 언어 모델 Q4_K_M + 이미지 부분 mmproj Q8_0.
- 파일별 크기·sha256·받은 곳은 3절 표에 적는다.

## 3. 받은 파일 (12-03, sha256은 받은 뒤 직접 계산해 게시 값과 대조, 모두 일치)
| 파일 | 크기 | sha256 | 라이선스 | 받은 곳 |
|---|---|---|---|---|
| `llama-b12556-bin-win-vulkan-x64.zip` | 38,690,012 B | `73f3346fbbad14db8f5a5b35c4e9dbae7debf306309bfc77aca4a17096cb2f93` | MIT | https://github.com/ggml-org/llama.cpp/releases/download/b12556/llama-b12556-bin-win-vulkan-x64.zip (릴리스 b12556, 커밋 50518b64c6f2) |
| `Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf` | 4,683,072,032 B | `9258bf05b12686d097ff3b6b18d968ab393649780aa2b3cd67fec43d50554392` | Apache-2.0 | https://huggingface.co/ggml-org/Qwen2.5-VL-7B-Instruct-GGUF/resolve/508edd0afaa66bb9e9f40587acc2184f02daf1f6/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf |
| `mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf` | 853,119,712 B | `2ddb555391bae966e412deab9e07b58afa18bcc06930ba0f1c78a3695ab9e506` | Apache-2.0 | 같은 저장소·리비전의 `mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf` |

- 위치: `C:\lollolfc-ai\llama-b12556\`(압축 푼 실행 파일 53개), `C:\lollolfc-ai\models\`. 합 약 5.6 GB.
- 지울지 남길지는 PM·사용자가 정한다. 그때까지 그대로 둔다.

## 4. 결과 (12-03, 1.1–1.3 규칙 그대로 한 번 실행)
### 4.1 장면별
- 동작·팀 표기: AI가 낸 값 / #39 규칙의 주장. '맞음' 항목은 주장이 정답이다. '아님' 항목은 정답을 모른다.

| # | 항목 | 종류 | 쿼터·시각 | E1 | #39 주장(동작/팀) | AI 답(동작/팀) | 동작 같음 | 팀 같음 |
|---|---|---|---|---|---|---|---|---|
| 1 | #5 | 슛 후보 | 3Q 441.2초(7분 21.2초) | 맞음 | shot / white | pass / white | X | O |
| 2 | #12 | 슛 후보 | 3Q 121.6초(2분 1.6초) | 맞음 | shot / white | pass / white | X | O |
| 3 | #33 | 슛 후보 | 4Q 67.2초(1분 7.2초) | 맞음 | shot / pink | pass / pink | X | O |
| 4 | #34 | 슛 후보 | 2Q 364.8초(6분 4.8초) | 맞음 | shot / white | pass / white | X | O |
| 5 | #37 | 슛 후보 | 1Q 184.8초(3분 4.8초) | 맞음 | shot / pink | pass / white | X | X |
| 6 | #40 | 슛 후보 | 4Q 389.8초(6분 29.8초) | 맞음 | shot / pink | pass / pink | X | O |
| 7 | #18 | 슛 후보 | 2Q 79.2초(1분 19.2초) | 아님 | shot / white | pass / white | X | O |
| 8 | #29 | 슛 후보 | 1Q 1098초(18분 18.0초) | 아님 | shot / pink | pass / white | X | X |
| 9 | #36 | 슛 후보 | 1Q 960.8초(16분 0.8초) | 아님 | shot / pink | pass / white | X | X |
| 10 | #3 | 패스 | 4Q 78.8초(1분 18.8초) | 아님 | pass / white | pass / white | O | O |
| 11 | #6 | 패스 | 3Q 714.2초(11분 54.2초) | 맞음 | pass / pink | pass / pink | O | O |
| 12 | #19 | 패스 | 1Q 850초(14분 10.0초) | 맞음 | pass / white | pass / white | O | O |
| 13 | #21 | 패스 | 3Q 1075.8초(17분 55.8초) | 맞음 | pass / pink | pass / pink | O | O |
| 14 | #27 | 패스 | 2Q 490.8초(8분 10.8초) | 맞음 | pass / white | pass / white | O | O |
| 15 | #32 | 패스 | 3Q 22.4초(0분 22.4초) | 맞음 | pass / white | pass / white | O | O |
| 16 | #9 | 공 뺏김 | 3Q 111.4초(1분 51.4초) | 맞음 | tackle / pink | pass / white | X | X |
| 17 | #11 | 공 뺏김 | 3Q 349.4초(5분 49.4초) | 맞음 | tackle / pink | pass / pink | X | O |
| 18 | #26 | 공 뺏김 | 1Q 907.4초(15분 7.4초) | 맞음 | tackle / pink | pass / white | X | X |
| 19 | #7 | 공 뺏김 | 2Q 708.4초(11분 48.4초) | 아님 | tackle / pink | pass / white | X | X |
| 20 | #16 | 공 뺏김 | 2Q 963.6초(16분 3.6초) | 아님 | tackle / pink | pass / pink | X | O |

- AI는 20개 모두 `"action": "pass"`, `"ball_visible": true`라고 답했다. JSON은 20개 모두 읽혔다.

### 4.2 셈
| 잰 것 | 값 |
|---|---|
| '맞음' 14개 동작 맞힘 | **5/14** (패스 5/5, 슛 0/6, 뺏김 0/3). 패스 5개는 '늘 pass'라서 맞은 것 |
| '맞음' 14개 팀 맞힘 | **11/14** (패스 5/5, 슛 5/6, 뺏김 1/3). 늘 'white'라고 답하면 6/14 |
| '아님' 6개 거름(AI 동작 ≠ 주장) | 5/6. 늘 'pass'라 슛·뺏김 주장은 모두 거르고 패스 주장(#3)은 못 거름 |
| AI를 확인 필터로 쓰면 | 남는 6개 중 5개 맞음(정밀도 0.83), '맞음' 14개 중 5개만 남음. 사실상 '패스만 남기기'와 같다 |
| #39 규칙(이 20개) | 14/20(0.70), 뽑기 비율로 정해진 값 |
| 장면당 시간 | 8.2–9.6초(모델 불러오기 약 3.9초 포함). 불러온 뒤로는 그림 5장 넣기 약 2.6초(장당 0.25–0.42초) + 답 약 1.7초, 약 4.4초 |
| 메모리 | GPU 전용 메모리 최대 약 6.3 GB(6,476 MB, RX 9070 XT 16 GB), 프로세스 최대 4.6 GB |
| GPU | Vulkan, 프로젝트 `analysis/work/train/.gpu.lock`을 배타로 열고 한 번에 한 장면씩 |

### 4.3 판단
- **동작 판별은 쓸 수 없다.** 동작을 장면과 상관없이 늘 'pass'로 답했다. 1.4 기준(동작 10/14 이상)에 크게 못 미친다. 필터 정밀도 0.83도 0.85 기준 아래이고, 맞는 이벤트를 14개 중 9개 버린다.
- **팀(공 가진 쪽 색)은 신호가 있다.** 11/14로 '늘 흰색'(6/14)보다 낫다. 다만 14개라 구간이 넓고, #39 규칙의 팀 판정도 이미 대부분 맞는다(E1에서 틀린 원인 중 팀 색 오류는 10건 중 1건).
- **결론: 지금은 쓰지 않는다.** 보조로 넣을 근거가 없다.
- 속도는 쓸 만한 수준이다. 2초마다 한 번 묻는다면 25분 쿼터 하나에 750번 × 약 4.4초 = 약 55분(모델은 한 번만 불러온다고 가정, 재지 않음).

### 4.4 한계와 다음 후보(별도 승인 필요, 지금은 하지 않음)
- 본 실행 전 장면 1 하나로 시험 실행을 했다. 그때 `--image`를 여러 번 주면 마지막 한 장만 쓰인다는 경고를 보고, 쉼표 목록으로 5장을 넣도록 고쳤다(본 실행은 5장 모두 들어감, 로그 'total = 11' 조각). 질문·설정·장면은 바꾸지 않았다.
- 장면 20개, 질문 1개, 한 번 실행이다. 결과는 방향만 본다.
- 실행 로그에 'Qwen-VL은 그림 토큰이 최소 1024개 필요, `--image-min-tokens 1024`를 써 보라'는 경고가 있었다. 기본값으로 돌렸다(규칙 고정). 공이 화면에서 몇 px라 해상도 부족이 원인일 수 있다.
- 다음에 해 볼 수 있는 것: 공 둘레를 잘라 크게 넣기, `--image-min-tokens 1024`, 더 큰 모델(32B는 이 GPU에 무리), 질문을 '공이 골문 쪽으로 빠르게 가는가' 같은 예/아니오로 쪼개기. 모두 같은 표본으로 고르면 과적합이라 새 표본이 필요하다.
- 외부 요청: 모델·실행 파일 경로를 직접 줬고 내려받기 옵션(`-hf` 등)은 쓰지 않았다. 실행 중 네트워크를 따로 재지는 않았다.
- 실행 스크립트·질문·원 출력: `C:\lollolfc-ai\run41.ps1`, `C:\lollolfc-ai\prompt41.txt`, `C:\lollolfc-ai\out41\`(프로젝트 밖, 커밋 안 함). 장면 프레임 사본: `C:\lollolfc-ai\scenes\`.
