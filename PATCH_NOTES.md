# Local MVP patch notes

- Qwen-extracted values must be grounded in the uploaded source text; unsupported generated values are rejected.
- Exact duplicate active/pending facts are ignored rather than inserted again.
- Uploaded document evidence is linked to extracted/flagged memory claims for TrustChain's existing text-support review.
- Existing UI, SQLite schema, and backend modules are retained.

Run with `streamlit run app.py` after activating the existing virtual environment.

Limitations: TrustChain matching is advisory, not document authentication. Existing duplicate rows are not deleted. Back up `data/memorymesh.db` before replacing project files.
