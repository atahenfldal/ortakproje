# ServisNet (IND 496 Grup 6 — BM kısmı)

Kurumsal servis için talep tahmini ve dinamik sabah rota planlaması. Plan: `docs/PLAN.md`, kararlar: `docs/KARARLAR.md`,
veri sözleşmesi: `docs/SOZLESME.md`.

## Kurulum (Windows PowerShell, repo kökünden)
```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Test
```
.venv\Scripts\python -m pytest -q
```
