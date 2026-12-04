import re
import time

import ollama

MODEL = "qwen2.5-coder:7b"

# Always talk to the Ollama server on THIS machine, even if an OLLAMA_HOST
# environment variable is set to something else. Change the port here only if
# your local Ollama does not use the default 11434.
LOCAL_HOST = "http://localhost:11434"
if MODEL.endswith(("-cloud", ":cloud")):
    raise SystemExit("MODEL is an Ollama cloud model. Use a local model from `ollama list`.")
_client = ollama.Client(host=LOCAL_HOST)

SYSTEM = (
    "You are a precise Java and Spring Boot assistant. Follow the requested "
    "format exactly. Output only the requested document: no introduction, "
    "no closing remarks, no source code."
)


def ask(
        prompt: str,
        temperature: float = 0.2,
        system: str = SYSTEM,
        num_ctx: int = 4096,
        num_predict: int | None = None,
) -> str:
    """Call Ollama with retries, and strip any <think> block."""
    options = {"temperature": temperature, "num_ctx": num_ctx}
    if num_predict:
        options["num_predict"] = num_predict

    last_error = None
    for attempt in range(1, 4):
        try:
            r = _client.chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                options=options,
                keep_alive="10m",
            )
            text = r.message.content or ""
            return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        except ollama.ResponseError as e:
            last_error = e
            print(f"  Ollama error (attempt {attempt}/3): {e}")
            time.sleep(5)
    raise RuntimeError(f"Ollama failed 3 times: {last_error}")