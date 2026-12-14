#!/bin/bash
# 팀 파인튜닝 Qwen(smartsort400-f16.gguf)을 젯슨 GPU로 실행 (llama.cpp 직접 빌드 불필요, 14주차 docker 이미지 사용)
#   ./start_llm.sh         켜기   (~/models/smartsort400-f16.gguf 필요)
#   ./start_llm.sh stop    끄기
#   CTX=1024 ./start_llm.sh   메모리 부족(OOM)이면
CTX=${CTX:-2048}
GGUF=${GGUF:-smartsort400-f16.gguf}   # 팀 최종 모델 (Sort400 학습). 다른 모델은 GGUF=파일명 ./start_llm.sh
docker rm -f fc_llm >/dev/null 2>&1
[ "$1" = "stop" ] && { echo "서버를 껐습니다."; exit 0; }
[ -f "$HOME/models/$GGUF" ] || { echo "~/models/$GGUF 없음 → cp trained_v2/$GGUF ~/models/"; exit 1; }
sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'
docker run -d --name fc_llm --runtime=nvidia --network host \
  -v "$HOME/models:/models" \
  ghcr.io/nvidia-ai-iot/llama_cpp:r36.4-tegra-aarch64-cu126-22.04 \
  llama-server -m /models/$GGUF --alias smartsort --jinja \
  -c $CTX -b 256 -ub 256 -ngl 99 --host 127.0.0.1 --port 8080 >/dev/null || exit 1
printf "서버 시작 중 (ctx $CTX)"
for i in $(seq 1 60); do
  curl -s localhost:8080/health | grep -q ok && { echo; echo "준비 완료 → http://127.0.0.1:8080"; exit 0; }
  [ -z "$(docker ps -q -f name=fc_llm)" ] && { echo; docker logs fc_llm 2>&1 | tail -8; echo "→ OOM이면: CTX=1024 $0"; exit 1; }
  sleep 2; printf "."
done
echo; echo "시간 초과: docker logs fc_llm 확인"; exit 1
