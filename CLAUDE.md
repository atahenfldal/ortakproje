# ServisNet — Claude Code kuralları

- Ortak kararlar yalnız bu dosyalardan okunur: `docs/KARARLAR.md`, `docs/SOZLESME.md`, `src/servisnet/contract.py`, `examples/toy3/`.
  Bunları değiştirme; değişiklik gerekiyorsa koordinatöre gerekçesiyle bildir.
- Dosya sahipliği `docs/SORUMLULUKLAR.md`'de. Kendi alanının dışındaki dosyayı düzenleme.
- `src/servisnet/validate/` hiçbir zaman `servisnet.routing` import etmez (K-11).
- Kaynak belgeler: `docs/kaynak/ara_rapor.txt`, `docs/kaynak/sunum.txt` (PDF/PPTX'ten çıkarılmış metin).
- Kanıtı olmayan sayı (tasarruf, başarı, performans) yazma. Belgede olmayan parametre = VARSAYIM etiketi.
- Kişi adı veya gerçek ev adresi kullanma; çalışanlar yalnız `E<şirket>-<no>` kimliğiyle.
- Komutlar (Windows, repo kökünden):
  - test: `.venv\Scripts\python -m pytest -q`
  - konsolda Türkçe karakter için: `$env:PYTHONIOENCODING="utf-8"` (bash: `PYTHONIOENCODING=utf-8`)
- Commit atma; koordinatör atar. İş bitince: değişen dosyalar / çalıştırılan komut / gözlenen çıktı / kalan sorunlar.
