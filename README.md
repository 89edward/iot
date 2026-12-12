# SmartSort 스마트 분리수거함

Jetson Orin Nano에서 Qwen2.5-0.5B-Instruct가 한국어 요청을 읽고, 초음파 감지와 MobileNetV3-Small의 캔·종이·페트병 분류 결과를 바탕으로 Arduino에 배출 또는 LED 명령을 보낸다.

## 구성과 배선

| 경로 | 내용 |
|---|---|
| SmartSort_Agent | agent.py, 도구 정의 contract.py, 모의 시험, Arduino 스케치 2개 |
| SmartSort_Can | OpenCV 분류기, ONNX, 원본 가중치와 변환 코드, 사진 평가 결과 |
| colab | [Qwen 학습 및 GGUF 변환 노트북](colab/SmartSort_Qwen320.ipynb) |
| dataset | 검수표, 학습 320대화, 시험 80대화, 시스템 프롬프트와 함수 정의, 초기 비교용 57대화 |
| results | 기본·튜닝 모델의 턴별 생성 기록 및 [채점 결과](results/metrics.json) |

| 장치 | 연결 |
|---|---|
| Logitech C270, Arduino Uno R3 | 각각 Jetson USB |
| HC-SR04 | Uno TRIG D6, ECHO D7, 5V, GND |
| 미끄럼틀, 게이트 | 각각 D9, D10 신호선. 서보에 맞는 외부 5V 전원과 Uno 공통 접지 |
| 알림 LED | Uno 내장 LED |

데이터 검수와 Qwen 학습은 reviewer-01이 담당했다. 팀의 다른 두 구성원은 Jetson 통합을 진행 중이다. 최종 장비의 JetPack 버전과 보정값, 시연 영상 링크는 실물 검증 후 기록한다.

## 1. Jetson 환경 준비

설치와 모델 다운로드에는 인터넷이 필요하다. 아래 명령은 홈 폴더에서 새로 복제하는 경우다. 기존 폴더가 있으면 다른 경로에 복제하고 아래 경로도 맞춘다.

```bash
cd ~
sudo apt update
sudo apt install -y git cmake build-essential curl python3-opencv python3-numpy python3-serial
git clone https://github.com/89edward/iot.git
cd ~/iot
cat /etc/nv_tegra_release
python3 SmartSort_Agent/check_agent.py
python3 SmartSort_Can/predict.py --camera 0
```

모의 검사는 모델과 카메라 응답을 대체하며 마지막에 “모의 오케스트레이터 및 인자 검사 통과”를 출력한다. 카메라 시험은 실제 한 프레임을 읽는다. 분류기는 224×224 RGB 이미지를 정규화하고 can, paper, pet 순으로 점수를 반환한다. Jetson은 저장소의 sort.onnx를 바로 읽는다.

원본 가중치로 ONNX를 다시 만들 때만 별도 PC 환경에서 다음을 실행한다.

```bash
python -m pip install torch==2.6.0 torchvision==0.21.0 onnx
python SmartSort_Can/export_onnx.py
```

캔 학습 데이터 보강 출처는 [Drinking Waste Classification](https://www.kaggle.com/datasets/arkadiyhacks/drinking-waste-classification)이다. OpenCV DNN에서 보강 모델은 기존 사진 71/78장, 추가 사진 81/90장을 맞혔다. 세부 혼동행렬은 [evaluation.json](SmartSort_Can/evaluation.json), 별도 PyTorch 평가 결과는 [results.json](SmartSort_Can/results.json)에 있다.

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
ssh $jetson "mkdir -p ~/iot/SmartSort_Agent/trained"
scp "$env:USERPROFILE\Downloads\smartsort400-f16.gguf" "${jetson}:~/iot/SmartSort_Agent/trained/"
```

## 3. 로컬 서버와 제어 프로그램

Jetson 터미널 A에서 [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/b6500)를 CPU용으로 빌드한다. clone과 빌드는 최초 한 번만 실행한다.

```bash
cd ~/iot/SmartSort_Agent
git clone --depth 1 --branch b6500 https://github.com/ggml-org/llama.cpp llama-b6500
cmake -S llama-b6500 -B llama-b6500/build -DGGML_CUDA=OFF -DGGML_NATIVE=OFF -DLLAMA_CURL=OFF
cmake --build llama-b6500/build --target llama-server -j 2
./llama-b6500/build/bin/llama-server -m trained/smartsort400-f16.gguf --alias smartsort --host 127.0.0.1 --port 8080 --jinja -c 2048 -t 2
```

터미널 B에서 서버를 확인하고 실제 카메라와 모의 투입구로 시험한다.

```bash
cd ~/iot/SmartSort_Agent
curl http://127.0.0.1:8080/health
python3 agent.py "어떤 품목을 지원해?"
python3 agent.py "분류해서 맞는 통에 넣어줘." --mock-present --allow-dispense
```

## 4. Arduino 보정과 업로드

Arduino IDE에서 Arduino Uno와 실제 연결 포트를 선택하고 라이브러리 관리자에서 Servo를 설치한다. 시리얼 모니터는 115200 baud와 새 줄로 설정한다. 펌웨어 업로드 전에 보드에 사용하던 스케치를 백업한다.

1. TowerController/TowerController.ino를 기본 CALIBRATED=false로 올린다. 빈 상태와 투입 상태에서 각각 `t01 READ`, `t02 READ`를 입력해 거리를 측정한다. `t03 ALERT`로 LED를 확인한다.
2. 혼과 링크를 분리한 상태에서 CalibrateServo/CalibrateServo.ino를 올린다. `chute 90`, `gate 90`으로 한 축씩 중립을 확인한다. 전원을 끈 뒤 기구를 장착하고 걸림이 없는 범위에서 각도를 보정한다.
3. TowerController에 CAN_ANGLE, PAPER_ANGLE, PET_ANGLE, GATE_CLOSED, GATE_OPEN, PRESENT_CM 실측값을 넣고 CALIBRATED=true로 변경해 다시 업로드한다. 시리얼 모니터를 닫는다.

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
| 재촬영 후에도 불확실 | notify_user로 LED 알림 후 보류 |
| 응답 유실 | unknown을 보고하고 재투하를 보류한다. |

demo.jsonl에서 동일 session의 요청, 도구 응답, Qwen 호출과 최종 답변을 대조한다. DONE은 서보 동작 주기 완료를 뜻한다. 실제 낙하는 영상으로 확인한다. `tegrastats --interval 1000 | tee performance.log`로 메모리와 전력을 기록한다. TensorRT 정밀도별 지연시간과 실물 성공률은 아직 측정 전이다.

## 6. Colab 결과 검증

저장소 루트에서 `python3 results/verify.py`를 실행한다. 시험셋 해시와 274개 턴의 정답 및 채점 결과를 다시 확인한다.

| 동일 80대화의 평가 지표 | 기본 모델 | 320대화 튜닝 |
|---|---:|---:|
| 함수명·인자 일치 | 32/194 (16.49%) | 193/194 (99.48%) |
| 무호출 형식 준수 | 21/80 (26.25%) | 71/80 (88.75%) |
| 빈 문자열이 아닌 응답 | 274/274 | 274/274 |

각 단계에 정답 이력을 제공했다. 무호출 평가는 응답 형식만 검사한다. 조회 10건 중 5건에서 모델이 불필요하게 배출을 요청했다. Python이 요청별 배출 허용 여부를 검사하므로 조회와 배출을 별도로 실행한다. 실제 장치의 성공률은 별도 기록한다.
