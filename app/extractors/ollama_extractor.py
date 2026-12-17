"""OPTIONAL: extraction with a free local model via Ollama (https://ollama.com).
No API key, no per-call cost; runs on your machine.

    ollama pull llama3.2        # one-time download
    python -m eval.run_eval --extractor ollama --model llama3.2

Model output must validate against the same Extraction schema as the rule
extractor. If it doesn't, every field is marked ambiguous and the packet goes
to review; model output is never trusted just because it parsed."""
from __future__ import annotations

import json
import urllib.request

from pydantic import ValidationError

from app.checker import CRITICAL_FIELDS
from app.models import DocType, Extraction

PROMPT = """Extract fields from this OCR'd healthcare credential document.
Return ONLY a JSON object with these keys (use null when unsure, never guess):
doc_type: one of "rn_license", "bls", "tb_test"
holder_name, license_number, issuing_state (2-letter code), issuer (full organization name),
issue_date, expiration_date, test_date (all dates as YYYY-MM-DD; for "MM/YYYY" use the last day of that month),
tb_type: "igra" (blood test, e.g. QuantiFERON) or "skin" (TST/PPD/Mantoux),
tb_result: "negative" or "positive"

Document:
{text}"""


class OllamaExtractor:
    def __init__(self, model: str = "llama3.2", host: str = "http://localhost:11434", timeout: int = 120):
        self.name = f"ollama:{model}"
        self.model, self.host, self.timeout = model, host, timeout

    def _call(self, text: str) -> str:
        body = json.dumps({"model": self.model, "prompt": PROMPT.format(text=text),
                           "format": "json", "stream": False, "options": {"temperature": 0}}).encode()
        req = urllib.request.Request(f"{self.host}/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read())["response"]

    def extract(self, text: str) -> Extraction:
        try:
            data = json.loads(self._call(text))
            data = {k: v for k, v in data.items() if k in Extraction.model_fields and v not in ("", "null")}
            x = Extraction.model_validate(data)
        except (ValidationError, json.JSONDecodeError, KeyError, ValueError):
            return Extraction(ambiguous_fields=["unparseable_model_output"])
        if x.doc_type is not None:
            x.ambiguous_fields = sorted({f for f in CRITICAL_FIELDS[x.doc_type] if getattr(x, f) is None})
        return x
