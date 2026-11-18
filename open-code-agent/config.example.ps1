# Local profile. Run this in the current PowerShell session.
$env:CODEAGENT_LOCAL_MODEL = 'qwen2.5-coder:7b-instruct-q4_K_M'
# Remote profile only. Set CODEAGENT_URL to the server's OpenAI-compatible /v1 base.
# Set CODEAGENT_MODEL to the ID advertised by the server and CODEAGENT_KEY in your session.
# Benchmark metadata: set CODEAGENT_MODEL_REVISION to the served weight digest.
