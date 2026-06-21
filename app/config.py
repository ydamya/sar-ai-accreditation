
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = BASE_DIR / "docs"
GENERATED_DIR = BASE_DIR / "generated"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DB_PATH = BASE_DIR / "sar_system.db"

# LLM — set USE_LLM=true and start Ollama before running the server.
# Default model is Qwen 2.5 7B (`ollama pull qwen2.5:7b`); set OLLAMA_MODEL to
# override (e.g. "llama3.2", "qwen2.5:14b", "mistral-nemo:12b").
USE_LLM = os.getenv("USE_LLM", "false").lower() == "true"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")

# Embedding model used for semantic evidence search. Pull with
# `ollama pull nomic-embed-text`. Override via OLLAMA_EMBED_MODEL.
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

# LLM response cache — disk-based, keyed by (prompt, model, temperature,
# num_predict). Identical re-runs return instantly.
LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "true").lower() == "true"
LLM_CACHE_DIR = BASE_DIR / "llm_cache"

# Semantic evidence search via sqlite-vec. Falls back to keyword search
# when the vector store can't be built (no embedding model, no library).
USE_SEMANTIC_EVIDENCE = os.getenv("USE_SEMANTIC_EVIDENCE", "true").lower() == "true"
VECTOR_DB_PATH = BASE_DIR / "evidence_vectors.db"

# Background job queue (SQLite-backed). When true, /api/run returns
# immediately with a job_id and the pipeline executes on a worker thread.
USE_JOB_QUEUE = os.getenv("USE_JOB_QUEUE", "true").lower() == "true"

# MCP — set USE_MCP=true and start mcp_server.py before running the server
USE_MCP = os.getenv("USE_MCP", "false").lower() == "true"
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8001/mcp")

# External data adapter endpoints — when set, adapters fetch from these
# instead of the local JSON files. Empty/unset means use local fallback.
NACID_API_URL = os.getenv("NACID_API_URL", "")
NACID_API_KEY = os.getenv("NACID_API_KEY", "")
ERP_API_URL = os.getenv("ERP_API_URL", "")
ERP_API_KEY = os.getenv("ERP_API_KEY", "")
RESEARCH_API_URL = os.getenv("RESEARCH_API_URL", "")
RESEARCH_API_KEY = os.getenv("RESEARCH_API_KEY", "")
ADAPTER_TIMEOUT_SEC = int(os.getenv("ADAPTER_TIMEOUT_SEC", "20"))

# API key auth — when set, all /api/* endpoints require X-API-Key header
API_KEY = os.getenv("SAR_API_KEY", "")

# Default DOCX template — if set and exists, used instead of blank Document()
DOCX_TEMPLATE_PATH = os.getenv("DOCX_TEMPLATE_PATH", "")

# Default XLSX template (the official NEAA Form-DP-10).
# If unset, falls back to data/Form-DP-10-template.xlsx when present.
XLSX_TEMPLATE_PATH = os.getenv("XLSX_TEMPLATE_PATH", "")
