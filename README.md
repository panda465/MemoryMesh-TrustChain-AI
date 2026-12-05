# MemoryMesh + TrustChain MVP

## Run (Windows PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

Optional local model:
```powershell
ollama pull qwen2.5:3b
ollama serve
```
The app works without Ollama. All demo records are fictional. Evidence review is advisory text matching, not authentication or legal verification.


## Conversational document extraction update

The document upload pipeline now asks the configured local Ollama model for JSON facts and validates the response. If the model returns malformed/empty output, a conservative fallback parser recognises the included demonstration patterns (occupation, employer, joining date, location, email and phone). Uploaded source text is also retained as a TrustChain evidence record; this does not authenticate the source.

For the sample profile document, the expected extracted facts are:
- occupation = Data Scientist
- employer = Northstar Analytics
- joining_date = 2025-03-15

The occupation should be flagged if an active Software Engineer memory already exists. Employer and joining date are stored as separate attributes. This is still an MVP: extraction is limited to supported fact types and the fallback parser is not a general document-understanding system.
