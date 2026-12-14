# SmartSort | 5조 스마트 분리수거함

Jetson Orin Nano에서 Qwen이 한국어 요청과 MobileNetV3-Small의 분류 점수를 읽고 Arduino의 미끄럼틀과 게이트를 제어한다.

[최종 시연 영상 MP4 · 1분 17초](docs/SmartSort_Demo.mp4) · 접근 감지, 대시보드, 캔·종이 배출, 보류함 전환, 만수 차단. [실물 시험 요약](docs/field.md) · [실행 순서](#start) · [Qwen 학습](colab/SmartSort_Qwen320.ipynb)

**12월 14일** · 사진 분류 138/141 (97.9%) · 시험표 26/27 (96.3%) · 별도 투입 집계 24회 자동, 13회 보류. 제출 영상은 한 편으로 편집한 1920×1080 HEVC 파일이다.

[3D 출력물과 조립 변경 사항](SmartSort_STL/README.md) · [최초 설계 8개](SmartSort_STL/original) · [수정 부품 3개](SmartSort_STL/modified)

[최종 결선도](docs/wiring_1214.png) · [편집용 SVG](docs/wiring_1214.svg) · [시험표](trials.csv)

## 시스템 구성

![투입 감지와 품목 분류에서 서보 제어까지](docs/system.png)

| 연결 | 기능 |
|---|---|
| C270, Uno R3 | Jetson USB 5V · L4T R36.4.7 · MAXN_SUPER |
| 적외선 D8, PIR D2 | 투입 확인과 사람 접근 감지 |
| 초음파 TRIG/ECHO | 캔 D4/D5, 종이 D6/D7, 페트 D11/D12, 보류함 D13/D3 |
| SG90 미끄럼틀 D9 | 왼쪽부터 캔 20°, 종이 60°(대기), 페트 105°, 보류함 150° |
| SG90 게이트 D10 | 닫힘 90°, 열림 180°, 1.5초 유지 |
| LCD A4/A5 | 1602 I2C 0x27. LED 스틱(A0)과 MQ-135(A3)는 미장착 |

Qwen의 도구는 투입 상태를 읽는 `read_intake`, 영상을 분류하는 `classify_item`, 배출을 요청하는 `dispense_item`, 확인이 필요한 상황을 알리는 `notify_user`다. 일반 질문은 센서를 조회하지 않는다. BINS로 재질별 세 통, BINM으로 보류함 채움량을 읽는다. 4번 보류함은 재촬영 후에도 불확실한 물체를 사람이 확인하는 곳이다.

## 파일 구성

- SmartSort_Agent에는 Jetson 에이전트, 무인 모드, 센서 판정과 모의 시험이 있다.
- SmartSort_Can/sort.onnx는 배포용 모델이다. 이전 모델의 PTH와 평가 자료는 baseline에 분리했다.
- arduino/TowerController_v3가 실물 제어용이며 HardwareTest, ServoCalib는 보정용이다.
- colab에는 두 모델의 노트북, dataset에는 검수표와 학습·시험 JSONL, results에는 Qwen의 턴별 출력과 채점기가 있다.
- tools의 선택적 카메라 웹 화면은 인증 없이 네트워크에 공개되므로 격리된 환경에서만 사용한다.

## 전문가 모델과 재현 범위

[깔때기 재학습 노트북](colab/SmartSort_Retrain_Funnel.ipynb)에서 가중치를 불러와 학습하고 마지막 ONNX 내보내기 셀을 실행한다. 추론만 할 때는 저장소의 모델을 그대로 쓴다. 원본 학습 사진 및 새 PTH는 미포함이다. [실험 기록](colab/retrain_results.json)의 117장에는 학습과 중복된 사진이 있어 전체 정확도는 채택하지 않았다.

최종 시험은 12월 14일 새 사진 141장을 사용했다. [재학습 결과](colab/retrain_results_1214.json) 기준 82.3% → 97.9%, 확신 오분류 1장(0.7%). 훈련 사진 수와 로그 범위는 [시험 기록](docs/field.md)을 참고한다.

<a id="start"></a>
## 1. 설치와 파일 확인

새 환경에서는 홈 폴더에서 `git clone https://github.com/89edward/iot.git`으로 받는다. 예시 경로는 ~/iot다. 기존 장비 폴더는 먼저 백업한다. 팀원 기록의 홈 경로 대신 이 묶음의 SmartSort_Can에서 모델과 empty_ref를 읽는다. 기존 smartsort400 GGUF 서버가 127.0.0.1:8080에 있으면 2~3절을 생략한다. GGUF는 2절에서 생성한다.

```bash
sudo apt update
sudo apt install -y git cmake build-essential curl python3-opencv python3-numpy python3-serial
cd ~/iot
python3 SmartSort_Agent/check_agent.py
python3 SmartSort_Agent/check_v3.py
python3 SmartSort_Agent/check_intake.py
python3 SmartSort_Can/predict.py --camera 0
```

계약 파일은 팀 요청대로 유지했다. read_intake 설명에 남은 초음파 거리는 과거 학습용이며 실물에서는 적외선과 영상으로 감지하고 거리는 null이다.
## 2. Qwen 파인튜닝과 모델 전송

[Colab에서 열기](https://colab.research.google.com/github/89edward/iot/blob/main/colab/SmartSort_Qwen320.ipynb) 후 GPU 런타임에서 위에서부터 실행한다. 직접 내려받은 ipynb를 Colab에 업로드해도 된다. 노트북에는 검수표와 데이터 사본이 들어 있다. dataset 폴더만 수정해도 내장 사본은 자동으로 갱신되지 않는다.

1. 학습 320, 시험 80, 미검수 0을 확인한다. 센서·도구 응답은 합성 데이터다.
2. 기본 모델을 평가한다. 기존 57대화 재학습은 선택 사항이며 이번 실험은 compare_57=False로 진행했다.
3. 기본 모델에서 LoRA 학습을 시작한다. q_proj와 v_proj에 rank 8, alpha 16, 학습률 0.0002, 배치 2, 2에폭을 사용한다.
4. 동일한 시험 대화로 재평가한다. Sort400_expanded.zip과 adapter.zip, 실행 출력이 포함된 노트북을 보관한다.
5. 마지막 변환 셀을 실행해 smartsort400-f16.gguf를 내려받는다. 이 파일은 Colab에서 생성한다.

Windows PowerShell에서 Jetson으로 전송한다.

```powershell
$jetson = Read-Host "Jetson 계정@IP"
ssh $jetson "mkdir -p ~/models"
scp "$env:USERPROFILE\Downloads\smartsort400-f16.gguf" "${jetson}:~/models/"
```

## 3. 로컬 서버와 제어 프로그램

시연과 속도 측정에는 NVIDIA Docker GPU 서버를 사용했다. Jetson에서 NVIDIA 런타임과 Docker 권한을 준비하고 인터넷 차단 전에 이미지를 받는다. 스크립트는 기존 fc_llm 컨테이너를 교체하므로 이름 충돌을 먼저 확인한다.

```bash
cd ~/iot/SmartSort_Agent
./start_llm.sh
# 종료할 때 ./start_llm.sh stop
```

Docker가 없는 경우 아래 CPU 방법으로 대체한다. Jetson 터미널 A에서 [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/b6500)를 CPU용으로 빌드한다. clone과 빌드는 최초 한 번만 실행한다.

```bash
cd ~/iot/SmartSort_Agent
git clone --depth 1 --branch b6500 https://github.com/ggml-org/llama.cpp llama-b6500
cmake -S llama-b6500 -B llama-b6500/build -DGGML_CUDA=OFF -DGGML_NATIVE=OFF -DLLAMA_CURL=OFF
cmake --build llama-b6500/build --target llama-server -j 2
./llama-b6500/build/bin/llama-server -m ~/models/smartsort400-f16.gguf --alias smartsort --host 127.0.0.1 --port 8080 --jinja -c 2048 -t 2
```

터미널 B에서 서버를 확인하고 실제 카메라와 모의 투입구로 시험한다.

```bash
cd ~/iot/SmartSort_Agent
curl http://127.0.0.1:8080/health
python3 agent.py "어떤 품목을 지원해?"
python3 agent.py "분류해서 맞는 통에 넣어줘." --mock-present --no-empty-check --allow-dispense
```

## 4. 장치와 보정

Arduino Uno에 Servo, LiquidCrystal I2C, Adafruit NeoPixel을 설치한다. LED가 없어도 컴파일에 라이브러리가 필요하다. 상단 표대로 연결한다. HardwareTest로 현장 각도를 확인하고 TowerController_v3를 업로드한다. 팀 보정값은 CALIBRATED=true다. USB 시리얼 115200 baud에서 줄바꿈과 함께 t01 READ, t02 BINS, t03 BINM, t04 STATUS를 차례로 보내고 모니터를 닫는다. 거리 오류(-1)는 배선을 점검한다. 빈 거리/만수 거리(cm)는 캔 28.1/7.9, 종이 28.0/6.7, 페트 28.2/12.2, 보류함 26.3/4.7이다.

카메라를 고정하고 깔때기를 비운다. 아래 캡처는 기존 기준 사진을 교체한다. 점수 0.15 미만은 빈 상태, 1.5 이상은 물체, 중간은 적외선을 따른다. 사진이나 카메라 오류는 배출을 막는다.

```bash
cd ~/iot/SmartSort_Agent
python3 empty_check.py --capture 10
python3 empty_check.py
```

Ctrl+C로 끝낸다. 무인 모드와 수동 명령은 동시에 실행하지 않는다. 먼저 조회 모드로 시험한다. PIR 연속 3회로 깨우고 기본 30초 후 대기한다. --idle 15로 조절할 수 있다.

```bash
python3 kiosk_v3.py --no-dispense --port /dev/ttyACM0
python3 kiosk_v3.py --port /dev/ttyACM0
```

12월 14일 캔 통 만수(90% 이상) 차단을 확인했다. 보류함도 같은 기준을 쓴다. SENSOR_FAULT는 모의 시험만 거쳤고 실물 미시행이다. 페트 배출 후 LCD에 Remove label/cap을 안내한다. 라벨 유무는 감지하지 않는다. Qwen의 품목 불일치나 한자 혼입 등을 감지하면 실행 결과로 안내를 교정하고 reply_fixed에 원문과 표시 문장을 남긴다.

별도 터미널에서 `cd ~/iot/SmartSort_Agent && python3 dashboard.py`를 실행하고 http://localhost:8002 를 연다. 인증 없이 모든 인터페이스에서 열리므로 격리망에서 쓴다. live_state.py가 기록한 마지막 사진, 점수, 함수 호출, 센서, 네 통의 채움량과 [결과](docs/evidence/01.png)를 보여준다. [만수 화면](docs/evidence/02.png)도 확인할 수 있다.

## 5. 통합 검증

터미널 A의 서버를 유지한다. 외부 인터넷을 차단한 Jetson에서 직접 화면과 키보드 또는 인터넷이 없는 LAN을 사용한다. 터미널 B에서 실제 포트와 카메라 번호를 맞춘다.

```bash
cd ~/iot/SmartSort_Agent
python3 agent.py "게이트는 열지 마. 어느 통에 해당하는지만 답해 줘." --port /dev/ttyACM0
python3 agent.py "분류해서 맞는 통에 넣어줘." --port /dev/ttyACM0 --allow-dispense
tail -n 30 demo.jsonl
```

| 조건 | 기대 호출 및 확인 사항 |
|---|---|
| 물체 없음 | read_intake에서 EMPTY 확인 후 배출 보류 |
| 조회 요청 | read_intake, classify_item 후 품목 보고. 조회할 때는 배출 허용 옵션을 빼야 한다. |
| 배출 요청 | 최신 frame_id와 품목이 일치하고 최고 점수 0.80 이상, 1·2위 차이 0.20 이상일 때 dispense_item을 허용한다. |
| 재촬영 후에도 불확실 | 배출 허용 시 notify_user(uncertain)로 보류함 이동, 조회 시 알림만 표시 |
| 응답 유실 | unknown을 보고하고 재투하를 보류한다. |

demo.jsonl에서 동일 session의 요청, 도구 응답, Qwen 호출과 최종 답변을 대조한다. DONE은 서보 동작 주기 완료를 뜻한다. 실제 낙하는 영상으로 확인한다. `tegrastats --interval 1000 | tee performance.log`로 메모리와 전력을 기록한다. 시험 기록과 측정 조건은 [field.md](docs/field.md)에 정리했다.

## 6. Colab 결과 검증

저장소 루트에서 `python3 results/verify.py`를 실행한다. 시험셋 해시와 274개 턴의 정답 및 채점 결과를 다시 확인한다.

| 동일 80대화의 평가 지표 | 기본 모델 | 320대화 튜닝 |
|---|---:|---:|
| 함수명·인자 일치 | 32/194 (16.49%) | 193/194 (99.48%) |
| 무호출 형식 준수 | 21/80 (26.25%) | 71/80 (88.75%) |
| 빈 문자열이 아닌 응답 | 274/274 | 274/274 |

각 단계에 정답 이력을 제공했다. 무호출 평가는 응답 형식만 검사한다. 조회 10건 중 5건에서 모델이 불필요하게 배출을 요청했다. Python이 요청별 배출 허용 여부를 검사하므로 조회와 배출을 별도로 실행한다. 실제 장치의 성공률은 별도 기록한다.

## 7. 성능 측정

Jetson의 별도 터미널에서 `tegrastats --interval 1000 | tee performance.log`를 시작하고 시연 후 Ctrl+C로 종료한다. 같은 시간대의 demo.jsonl과 대조한다. 로그에는 사용자 입력이 들어가므로 공개 전에 검토한다.

실제 서비스는 OpenCV DNN을 사용한다. TensorRT 단독 측정은 FP32 1.16 ms, FP16 0.94 ms였다. 실행 중 RAM 최대 4,627 MB, VDD_IN 최대 10.1 W, Qwen 생성 약 30 tok/s다.

```bash
cd ~/iot
bash tools/bench_trt.sh
# 대표 사진으로 보정한 INT8 캐시가 있을 때만 추가 비교
# bash tools/bench_trt.sh /path/to/calibration.cache
```

각 로그의 Latency와 GPU Compute Time을 확인한다. 전력 모드와 클럭, 입력 크기와 배치를 고정하고 엔진별 실제 계층 정밀도와 별도 정확도를 확인한다. 지원하지 않는 옵션이나 장치에서는 결과를 추정하지 않는다. 엔진 실행 시간은 카메라와 서보를 포함한 전체 시간과 구분한다.

## 8. 팀원 역할

- 김은수 — 대화 400건 검수, Qwen 학습·평가, 3D 초기 설계, GitHub·발표자료·보고서 정리
- 이수아 — Arduino 펌웨어, Jetson 연동, Qwen 오류 보완, USB 전원 문제 해결, 재학습 검증과 실물 시험 결과 정리
- 박하윤 — 기구 수정과 회전판 재설계, 보류함 제안, 실물 성능 확인, 사진·영상 촬영

이수아와 박하윤은 조립·배선, 센서 보정, MobileNetV3 재학습과 보류함·센서 결합·무인 모드 구현과 실물 시험을 함께 진행했다.

## 9. 제작과 검증

- 출력할 때는 원본 8개 중 gatehead, yaw, rotor를 [수정본 3개](SmartSort_STL/README.md)로 교체한다. 슈트는 기존 파일을 사용하고 채움 밀도와 무게추로 균형을 잡았다. 서보 장착 후 현장 수거함 위치를 기준으로 각도를 점검한다.
- 부가세 포함 부품비 16,610원과 배송비 2,700원의 합계는 19,310원이다. MQ-135는 구매했으나 설치하지 않았다.
- ChatGPT로 대화 데이터와 문서를 정리하고 센서 오류와 만수 처리를 검토했다. 대화 400건을 검수하고 제어·로그 모의 시험 18건을 실행했다.
- Claude는 펌웨어·에이전트 작성, 하드웨어 문제 해결, Colab 재학습 노트북 작성과 시험 결과 정리를 도왔다. 팀 장치에서 실행을 확인했다. 학습 사진이 섞인 117장 결과 95.7%는 제외했다. 12월 14일 새 사진 141장 중 138장을 맞혔다(97.9%).
- Claude로 STL 치수를 검토하고 수정 파일을 만들었다. yaw 소켓 받침판을 제거한 뒤 서보 장착을 확인했다. 회전판 구멍을 인두로 넓혀도 간섭이 남아 실측 후 중앙 구멍을 지름 20 mm로 다시 설계했다.
