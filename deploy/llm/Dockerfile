# The LLM server for the health summary (S6-13): llama-server from llama.cpp,
# on CPU. The image holds no model. The GGUF file is mounted at /models:
# from ~/models with Docker Compose, from a Cloud Storage bucket on Cloud Run
# (deploy/gcp/llm.sh). LLAMA_ARG_MODEL picks the file, and LLAMA_ARG_ALIAS is
# the model name that the API and the worker send (SUMMARY_LLM_MODEL).
#
# Cloud Run cannot pull images from ghcr.io, so Cloud Build copies this image
# to Artifact Registry. deploy/pin-base-images.sh pins the tag to a digest.
FROM ghcr.io/ggml-org/llama.cpp:server

# One request at a time: the worker sends one summary at a time. 4096 tokens
# hold the prompt (about 400) and the answer (at most 512).
ENV LLAMA_ARG_HOST=0.0.0.0 \
    LLAMA_ARG_PORT=8080 \
    LLAMA_ARG_CTX_SIZE=4096 \
    LLAMA_ARG_N_PARALLEL=1 \
    LLAMA_ARG_REASONING=off \
    LLAMA_ARG_MODEL=/models/Qwen3.5-2B-Q8_0.gguf \
    LLAMA_ARG_ALIAS=qwen

EXPOSE 8080
