# Local AI Deployment Studio

Serve trusted GGUF files on Windows 10/11 x64. A Go launcher owns a private Windows Job Object. The Python console manages one persistent llama.cpp server and a bounded, authenticated HTTP gateway. No cloud inference or telemetry.

![Live dashboard](screen.png)

## Quick start

1. Extract the entire release ZIP to a writable local directory. Run LocalAIDeploymentStudio.exe. Keep its console open. Use Exit studio to shut down.
2. In Model Library download [SmolLM2 Instruct Q4_K_M](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF) or register a trusted absolute path and publisher SHA-256. Registration references your original. Unregistering keeps it. Verify model terms separately.
3. Choose a profile and customize. Set layers to zero for CPU. Vulkan needs a compatible graphics driver. Save by name, then start. Use a different name to duplicate. Stop before editing. Context is per slot, so increasing parallelism increases memory cost.
4. Test in Playground. Settings copies the session API token. Supply it as LOCAL_TOKEN in your client environment. Browser examples use a variable of that name in the console origin. Copy buttons omit credentials.
5. Use Load Testing for local requests only. One client runs sequentially. Sustained runs until the deadline or 100 requests. Cancel first aborts one client after 5 ms. Code 0 indicates a client failure or abort. Hardware peaks are sampled system totals.

## Architecture and boundaries

~~~mermaid
flowchart LR
 UI[Browser] -->|Session key| Manager[Loopback console]
 Manager -->|Launch and stop| Engine[llama.cpp Vulkan or CPU]
 Client -->|Bearer| Gateway[Loopback API]
 Gateway --> Queue[Rate limit and bounded slots]
 Queue -->|Private port| Engine
 Engine --> GGUF
~~~

## HTTP reference

Authorization required for every public API route. Use 127.0.0.1 and the configured port. GET /health, /metrics (JSON), /v1/models. POST /v1/chat/completions accepts model (deployment name), messages (system/user/assistant with text content). POST /v1/completions uses a single prompt instead. Optional max_tokens, temperature, top_p, seed, stream. Streaming uses SSE with usage requested. No tools, images or full OpenAI parity. Errors use error.message. Expect 400 for validation, 401 authentication, 413 over 256 KiB, 429 capacity, 503 interrupted and 504 timeout. A stream can end early after headers. Cancellation closes the upstream connection and reclamation depends on engine scheduling.

~~~sh
curl http://127.0.0.1:18481/v1/chat/completions -H "Authorization: Bearer $LOCAL_TOKEN" -H "Content-Type: application/json" -d '{"model":"demo","messages":[{"role":"user","content":"Hello"}],"max_tokens":12}'
~~~
~~~python
import os
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:18481/v1", api_key=os.environ["LOCAL_TOKEN"])
print(client.chat.completions.create(model="demo",messages=[{"role":"user","content":"Hello"}],max_tokens=12))
~~~
~~~js
fetch("http://127.0.0.1:18481/v1/models",{headers:{Authorization:"Bearer "+LOCAL_TOKEN}}).then(r=>r.json()).then(console.log)
~~~

## Measurements

[Raw results](benchmark.json) from Windows 11, i7-12700H and RTX 3060 Laptop 6 GiB. Eight repeated warm prompts per case, max 12 generated tokens. Rows contain status, elapsed ms and completion tokens. Reused prompts may benefit from caching. These are smoke benchmarks, not sustained capacity predictions. Profiles change multiple variables. Dashboard latency uses the latest 500 completions, first token uses content-bearing streams only, tokens/s divides tokens by summed request duration, RPS counts completions over 10 seconds. Load tests use wall time. Validation and auth errors occur before admission. Queue overflow and rate rejection count as failures. NVIDIA monitoring uses nvidia-smi, available memory is an estimate, CUDA driver capability does not imply CUDA execution.

## Security and build

Only use trusted files, drivers and local clients on a single-user PC. Loopback HTTP is unencrypted. Protect console URL, clipboard, command line and browser session. The engine key is passed to its process. Model paths and configurations persist under %LOCALAPPDATA%/LocalAIDeploymentStudio. Logs retain lifecycle events in memory. Local privileged processes are outside the threat model. No public binding or automatic updates. Report vulnerabilities privately to the owner.

Build from a clean checkout with PowerShell 7, Go x64, curl and Windows tar via ./build.ps1. Use a fresh STUDIO_HOME and STUDIO_TEST=1, start the EXE and pass its quoted console URL and downloaded GGUF path to python test.py. Tests replace the demo configuration, use port 18481, write benchmark.json and close the test app. Timing checks require sufficiently long CPU prompts. 

MIT for original code. See NOTICE files, runtime/LICENSE.txt and engine/LICENSE-LLVM-OpenMP for Python, Go, OpenSSL, llama.cpp, JSON and OpenMP terms. Embedded Python includes Microsoft runtime components under their applicable redistributable terms. No weights included.
