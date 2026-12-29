import ctypes, datetime as dt, json, os, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path
import pygetwindow as gw

CONGELADO = getattr(sys, "frozen", False)
PASTA = Path(sys.executable if CONGELADO else __file__).parent
AQUI = Path(getattr(sys, "_MEIPASS", PASTA))
ACEITE = PASTA / ".termos_aceitos"
FUNDO, CARTAO, TEXTO, ROXO = "#0e1020", "#1a1d33", "#eeeeff", "#8b7bff"
CONECTOR = ({"command": str(PASTA / "VigiliaConector.exe"), "args": []} if CONGELADO
            else {"command": sys.executable, "args": [str(PASTA / "servidor.py")]})
CONFIG = {"mcpServers": {"vigilia": {**CONECTOR, "env": {"LIMITE_MINUTOS": "480"}}}}
proc = inicio = fim = None
pedido = ia_atual = ""

def acordado(ligar):
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if ligar else 0x80000000)

def termos():
    if ACEITE.exists():
        return True
    if messagebox.askyesno("Termos de uso", (AQUI / "TERMOS.md").read_text(encoding="utf-8") + "\nVocê aceita?"):
        ACEITE.write_text("aceito", encoding="utf-8")
        return True
    return False

def copiar():
    app.clipboard_clear()
    app.clipboard_append(json.dumps(CONFIG, indent=2))
    status.set("Configuração copiada. Cole nos conectores MCP locais da sua IA.")

def ligar_claude():
    arq = Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json"
    if not termos() or not messagebox.askyesno("Claude Desktop", f"Adicionar a Vigília em\n{arq}?"):
        return
    try:
        dados = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
        if arq.exists():
            shutil.copy(arq, arq.with_suffix(".backup.json"))
        dados.setdefault("mcpServers", {}).update(CONFIG["mcpServers"])
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, indent=2), encoding="utf-8")
        status.set("Feito. Feche o Claude Desktop por completo e abra de novo.")
    except (OSError, ValueError):
        status.set("Não consegui editar. Use Copiar configuração.")

def agendar():
    global inicio, fim, pedido, ia_atual
    if inicio or proc:
        return status.set("Já existe uma tarefa. Pare antes.")
    jogo, texto = lista.get(), tarefa.get("1.0", "end").strip()
    try:
        agora = quando = dt.datetime.now()
        duracao = dt.timedelta(minutes=int(minutos.get()))
        if hora.get().strip().lower() != "agora":
            h = dt.datetime.strptime(hora.get().strip(), "%H:%M")
            quando = agora.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0)
            if quando < agora:
                quando += dt.timedelta(days=1)
    except ValueError:
        return status.set("Use 'agora' ou HH:MM, e minutos em número.")
    if not jogo or not texto or not termos():
        return status.set("Escolha o jogo, escreva a tarefa e aceite os termos.")
    inicio, fim, ia_atual = quando, quando + duracao, ia.get()
    pedido = (f"Use o conector vigilia. Escolha a janela com título: {jogo}. Pesquise um guia atual. "
              f"Veja o inventário e pegue antes os itens essenciais. Se travar, procure outra saída; "
              f"se não der, pare. Não compre nem troque nada. Tarefa: {texto}. Ao terminar, use parar.")
    acordado(True)
    status.set(f"Começa {inicio:%d/%m %H:%M}. Para no máximo {fim:%H:%M}.")

def parar(motivo="Parado."):
    global proc, inicio
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    proc = inicio = None
    acordado(False)
    status.set(motivo)

def iniciar():
    global proc
    exe = shutil.which("muse" if ia_atual == "Muse Code" else "claude")
    if not exe:
        return parar(f"{ia_atual} não encontrado neste PC.")
    texto = pedido
    if exe.lower().endswith((".cmd", ".bat")):
        texto = re.sub(r'[&|<>^%!"\r\n]+', " ", texto)
    if ia_atual == "Muse Code":
        comando = [exe, "exec", texto]
    else:
        arq = PASTA / "mcp.json"
        arq.write_text(json.dumps(CONFIG), encoding="utf-8")
        comando = [exe, "-p", texto, "--mcp-config", str(arq), "--allowedTools", "mcp__vigilia"]
    with open(PASTA / "vigilia.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    status.set(f"Rodando. Para no máximo {fim:%H:%M}.")

def relogio():
    agora = dt.datetime.now()
    if inicio and not proc and agora >= inicio:
        iniciar()
    elif proc and proc.poll() is not None:
        parar("A IA encerrou. Confira o jogo." if proc.returncode == 0 else "Erro. Veja vigilia.log.")
    elif proc and agora >= fim:
        parar("Limite de tempo atingido.")
    app.after(1000, relogio)

app = tk.Tk()
app.title("Vigília")
app.configure(bg=FUNDO, padx=20, pady=12)
estilo = ttk.Style()
estilo.theme_use("clam")
estilo.configure("TCombobox", fieldbackground=CARTAO, foreground=TEXTO, background=CARTAO)
estilo.map("TCombobox", fieldbackground=[("readonly", CARTAO)], foreground=[("readonly", TEXTO)])
CAMPO = dict(bg=CARTAO, fg=TEXTO, insertbackground=TEXTO, relief="flat", font=("Segoe UI", 10))

def rotulo(texto, tamanho=10):
    tk.Label(app, text=texto, bg=FUNDO, fg=TEXTO, font=("Segoe UI", tamanho)).pack(anchor="w", pady=(8, 2))

def botao(texto, acao, cor=CARTAO, letra=TEXTO):
    tk.Button(app, text=texto, command=acao, bg=cor, fg=letra, relief="flat",
              font=("Segoe UI", 10, "bold"), pady=5).pack(fill="x", pady=3)

rotulo("Vigília", 22)
rotulo("Jogo (abra antes, em modo janela)")
lista = ttk.Combobox(app, state="readonly", width=52,
    postcommand=lambda: lista.config(values=[t for t in gw.getAllTitles() if t.strip()]))
lista.pack(fill="x")
rotulo("O que fazer")
tarefa = tk.Text(app, height=4, width=52, **CAMPO)
tarefa.pack(fill="x")
rotulo("Quando (agora ou HH:MM)")
hora = tk.Entry(app, **CAMPO); hora.insert(0, "agora"); hora.pack(fill="x", ipady=3)
rotulo("Tempo máximo (minutos)")
minutos = tk.Entry(app, **CAMPO); minutos.insert(0, "60"); minutos.pack(fill="x", ipady=3)
rotulo("IA para o agendamento")
ia = ttk.Combobox(app, state="readonly", values=["Muse Code", "Claude Code"])
ia.current(0); ia.pack(fill="x", pady=(0, 8))
botao("Agendar", agendar, ROXO, FUNDO)
botao("Parar", parar)
rotulo("Conector")
botao("Ligar no Claude Desktop", ligar_claude)
botao("Copiar configuração (outras IAs)", copiar)
status = tk.StringVar(value="Pronta. Parada de emergência: mouse no canto da tela.")
tk.Label(app, textvariable=status, bg=FUNDO, fg=ROXO, wraplength=380).pack(pady=8)
app.protocol("WM_DELETE_WINDOW", lambda: (parar(), app.destroy()))
relogio()
app.mainloop()
