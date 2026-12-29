from pathlib import Path
aqui = Path(__file__).parent
print((aqui / "TERMOS.md").read_text(encoding="utf-8"))
if input('Digite "ACEITO" para concordar: ').strip() == "ACEITO":
    (aqui / ".termos_aceitos").write_text("aceito", encoding="utf-8")
    print("Termos aceitos.")
else:
    print("Não aceito. O conector continuará bloqueado.")
