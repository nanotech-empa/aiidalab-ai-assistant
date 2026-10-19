# AiiDAlab AI Support (prototype)

A standalone AiiDAlab app that connects to a user's OpenAI-compatible Responses API,
retrieves relevant guidance from a bundled snapshot of the curated AiiDAlab support
memory, and optionally collects read-only evidence for an AiiDA process.

## What version 0.1 does

- accepts an API URL, model name, and API key; the key is held only by the live widget;
- answers general AiiDAlab support and parameter questions;
- runs only `verdi process status` and `verdi process report` for a supplied identifier;
- injects relevant memory sections and explicit provenance/scientific safety rules;
- keeps a short in-memory conversation and performs no process mutation.

It does not provide ChatGPT OAuth, persist credentials, submit calculations, mutate
processes, query live cluster status, or automatically inspect arbitrary files.

## Test locally

```bash
cd /home/jovyan/apps/aiidalab-ai-assistant
python -m pip install -e .
python -m pytest
```

The app is exposed through `start.py` using AiiDAlab's `get_start_widget` convention.
After installation, refresh the AiiDAlab home page or instantiate it in a notebook:

```python
from aiidalab_ai_assistant import SupportAssistantApp
SupportAssistantApp()
```

## Architecture

`app.py` owns the widgets, `client.py` is the provider boundary, `context.py` performs
small local retrieval, `diagnostics.py` contains the read-only evidence boundary, and
`knowledge/` is the reviewable support-memory snapshot. This separation is intended to
make a later switch to OAuth, another AI service, embeddings, or embedded app panels
possible without rewriting the safety logic.

## Next design decisions

1. Standalone support app versus a reusable assistant panel embedded in each app.
2. Static reviewed memory releases versus a signed/synchronized memory endpoint.
3. Which app schemas may be exposed for precise parameter suggestions.
4. Whether users may explicitly attach reports, structures, or selected node metadata.
