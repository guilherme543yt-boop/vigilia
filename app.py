import ctypes, datetime as dt, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path
import pygetwindow as gw

AQUI = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
PASTA = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
ACEITE = PASTA / ".termos_aceitos"
proc = inicio = fim = None
pedido = ""

def acordado(ligar):
    """Impede o Windows de dormir enquanto há tarefa."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if ligar else 0x80000000)

def limpar(texto):
    return re.sub(r'[&|<>^%"\r\n]+', " ", texto).strip()

def termos():
    if ACEITE.exists():
        return True
    if messagebox.askyesno("Termos de uso", (AQUI / "TERMOS.md").read_text(encoding="utf-8") + "\nVocê aceita?"):
        ACEITE.write_text("aceito", encoding="utf-8")
        return True
    return False

def agendar():
    global inicio, fim, pedido
    if inicio or proc:
        return status.set("Já existe uma tarefa. Pare antes.")
    jogo, texto = limpar(lista.get()), limpar(tarefa.get("1.0", "end"))
    try:
        agora = dt.datetime.now()
        duracao = dt.timedelta(minutes=int(minutos.get()))
        if hora.get().strip().lower() == "agora":
            quando = agora
        else:
            h = dt.datetime.strptime(hora.get().strip(), "%H:%M")
            quando = agora.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0)
            if quando < agora:
                quando += dt.timedelta(days=1)
    except ValueError:
        return status.set("Use 'agora' ou HH:MM, e minutos em número.")
    if not jogo or not texto or not termos():
        return status.set("Escolha o jogo, escreva a tarefa e aceite os termos.")
    inicio, fim = quando, quando + duracao
    pedido = (f"Use o conector vigilia. Escolha a janela {jogo}. Pesquise um guia atual antes "
              f"de jogar. Tarefa: {texto}. Não faça compras nem trocas. Ao terminar, use parar.")
    acordado(True)
    status.set(f"Começa {inicio:%d/%m %H:%M}. Para no máximo {fim:%H:%M}.")

def parar(motivo="Parado."):
    global proc, inicio
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    proc = inicio = None
    acordado(False)
    status.set(motivo)

def relogio():
    global proc
    agora = dt.datetime.now()
    if inicio and not proc and agora >= inicio:
        muse = shutil.which("muse")
        if muse:
            proc = subprocess.Popen([muse, "exec", pedido])
            status.set(f"Rodando. Para no máximo {fim:%H:%M}.")
        else:
            parar("Muse Code não encontrado.")
    elif proc and proc.poll() is not None:
        parar("Muse encerrou. Confira o jogo." if proc.returncode == 0 else "Muse deu erro.")
    elif proc and agora >= fim:
        parar("Limite de tempo atingido.")
    app.after(1000, relogio)

app = tk.Tk()
app.title("Vigília")

def campo(rotulo, widget):
    ttk.Label(app, text=rotulo).pack(anchor="w", padx=12, pady=(10, 2))
    widget.pack(fill="x", padx=12)
    return widget

lista = campo("Jogo (abra antes, em modo janela)", ttk.Combobox(app, state="readonly", width=50,
    postcommand=lambda: lista.config(values=[t for t in gw.getAllTitles() if t.strip()])))
tarefa = campo("O que fazer", tk.Text(app, height=5, width=50))
hora = campo("Quando (agora ou HH:MM)", ttk.Entry(app))
hora.insert(0, "agora")
minutos = campo("Tempo máximo (minutos)", ttk.Entry(app))
minutos.insert(0, "60")
status = tk.StringVar(value="Pronta.")
ttk.Button(app, text="Agendar", command=agendar).pack(pady=(12, 4))
ttk.Button(app, text="Parar", command=parar).pack()
ttk.Label(app, textvariable=status).pack(pady=10)
app.protocol("WM_DELETE_WINDOW", lambda: (parar(), app.destroy()))
relogio()
app.mainloop()
