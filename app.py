import ctypes, datetime as dt, json, os, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path
import pygetwindow as gw

CONGELADO = getattr(sys, "frozen", False)
PASTA = Path(sys.executable if CONGELADO else __file__).parent
AQUI = Path(getattr(sys, "_MEIPASS", PASTA))
DADOS = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia"
DADOS.mkdir(parents=True, exist_ok=True)
ACEITE, PREFS = DADOS / "termos_v2", DADOS / "preferencias.json"
FUNDO, CARTAO, TEXTO, ROXO = "#0e1020", "#1a1d33", "#eeeeff", "#8b7bff"
CONECTOR = ({"command": sys.executable, "args": ["--conector"]} if CONGELADO
            else {"command": sys.executable, "args": [str(PASTA / "app.py"), "--conector"]})
CONFIG = {"mcpServers": {"vigilia": {**CONECTOR, "env": {"LIMITE_MINUTOS": "480"}}}}
if "--conector" in sys.argv:
    import servidor
    servidor.mcp.run()
    sys.exit()
nomes = {}
proc = inicio = fim = None
pedido = ia_atual = ""

def acordado(ligar):
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if ligar else 0x80000000)

def termos():
    """Mostra os termos uma única vez. Recusou, o app fecha."""
    if ACEITE.exists():
        return True
    j = tk.Tk()
    j.title("Vigília - Termos de uso")
    j.configure(bg=FUNDO, padx=20, pady=16)
    caixa = tk.Text(j, width=64, height=20, wrap="word", bg=CARTAO, fg=TEXTO, relief="flat", padx=12, pady=10)
    caixa.insert("1.0", (AQUI / "TERMOS.md").read_text(encoding="utf-8").replace("**", "").replace("# ", ""))
    caixa.config(state="disabled")
    caixa.pack()
    li, ok = tk.BooleanVar(), []
    aceitar = tk.Button(j, text="Aceitar e abrir", state="disabled", bg=ROXO, fg=FUNDO, relief="flat", pady=6,
                        command=lambda: (ACEITE.write_text("aceito", encoding="utf-8"), ok.append(1), j.destroy()))
    tk.Checkbutton(j, text="Li e concordo com os termos", variable=li, bg=FUNDO, fg=TEXTO, selectcolor=CARTAO,
                   command=lambda: aceitar.config(state="normal" if li.get() else "disabled")).pack(pady=8)
    aceitar.pack(fill="x")
    tk.Button(j, text="Recusar e fechar", command=j.destroy, bg=CARTAO, fg=TEXTO, relief="flat").pack(fill="x", pady=4)
    j.mainloop()
    return bool(ok)

def nome(titulo):
    limpo = re.sub(r"(https?://|www\.)\S+", "", titulo).strip(" -|")
    return limpo[:55] or "Janela sem nome"

def atualizar_janelas(*_):
    nomes.clear()
    for titulo in gw.getAllTitles():
        if titulo.strip() and titulo != "Vigília":
            n = nome(titulo)
            while n in nomes:
                n += " (2)"
            nomes[n] = titulo
    digitado = lista.get().lower()
    achados = [n for n in nomes if digitado in n.lower()]
    lista.config(values=achados or list(nomes))

def achar_jogo():
    atualizar_janelas()
    digitado = lista.get().strip().lower()
    if not digitado:
        return ""
    return next((t for n, t in nomes.items() if digitado == n.lower()),
                next((t for n, t in nomes.items() if digitado in n.lower()), ""))

def ajuda():
    messagebox.showinfo("Como conectar a IA",
        "CLAUDE DESKTOP\n1. Clique em Ligar no Claude Desktop.\n2. Feche o Claude por completo e abra de novo.\n"
        "3. Peça: use a Vigília, liste as janelas e escolha meu jogo.\n\n"
        "CLAUDE CODE\nInstale, faça login e escolha Claude Code antes de Agendar.\n\n"
        "MUSE CODE\n1. Clique em Copiar configuração.\n2. Cadastre como conector MCP local no Muse Code.\n"
        "3. Faça login (muse login).\n\n"
        "OUTRAS IAS\nSó as que aceitam MCP local. Sites de chat não alcançam o seu PC.\n\n"
        "Se mudar o Vigilia.exe de lugar, ligue o conector de novo.")

def ver_log():
    arq = DADOS / "vigilia.log"
    if arq.exists():
        os.startfile(arq)
    else:
        status.set("Ainda não há registro.")

def copiar():
    app.clipboard_clear()
    app.clipboard_append(json.dumps(CONFIG, indent=2))
    status.set("Configuração copiada. Cole nos conectores MCP locais da sua IA.")

def ligar_claude():
    arq = Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json"
    if not messagebox.askyesno("Claude Desktop", f"Adicionar a Vigília em\n{arq}?"):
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
    jogo, texto = achar_jogo(), tarefa.get("1.0", "end").strip()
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
    if not jogo or not texto:
        return status.set("Escolha o jogo, e escreva a tarefa.")
    PREFS.write_text(json.dumps({"tarefa": texto, "minutos": minutos.get()}), encoding="utf-8")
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
        arq = DADOS / "mcp.json"
        arq.write_text(json.dumps(CONFIG), encoding="utf-8")
        comando = [exe, "-p", texto, "--mcp-config", str(arq), "--allowedTools", "mcp__vigilia"]
    with open(DADOS / "vigilia.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    status.set(f"Rodando. Para no máximo {fim:%H:%M}.")

def relogio():
    agora = dt.datetime.now()
    if inicio and not proc and agora < inicio:
        status.set(f"Começa em {str(inicio - agora).split('.')[0]}")
    if inicio and not proc and agora >= inicio:
        iniciar()
    elif proc and proc.poll() is not None:
        parar("A IA encerrou. Confira o jogo." if proc.returncode == 0 else "Erro. Veja vigilia.log.")
    elif proc and agora >= fim:
        parar("Limite de tempo atingido.")
    app.after(1000, relogio)

if not termos():
    sys.exit()
app = tk.Tk()
app.title("Vigília")
app.configure(bg=FUNDO, padx=22, pady=10)
app.attributes("-alpha", 0.0)
estilo = ttk.Style()
estilo.theme_use("clam")
estilo.configure("TCombobox", fieldbackground=CARTAO, foreground=TEXTO, background=CARTAO, arrowcolor=TEXTO)
estilo.map("TCombobox", fieldbackground=[("readonly", CARTAO)], foreground=[("readonly", TEXTO)])
CAMPO = dict(bg=CARTAO, fg=TEXTO, insertbackground=TEXTO, relief="flat", font=("Segoe UI", 10))

def rotulo(texto):
    tk.Label(app, text=texto, bg=FUNDO, fg=TEXTO, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 2))

def botao(pai, texto, acao, cor=CARTAO, letra=TEXTO):
    b = tk.Button(pai, text=texto, command=acao, bg=cor, fg=letra, relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), pady=5, padx=8)
    b.bind("<Enter>", lambda e: b.config(bg="#b9afff", fg=FUNDO))
    b.bind("<Leave>", lambda e: b.config(bg=cor, fg=letra))
    return b

def linha(*itens):
    q = tk.Frame(app, bg=FUNDO)
    q.pack(fill="x", pady=3)
    for texto, acao in itens:
        botao(q, texto, acao).pack(side="left", expand=True, fill="x", padx=2)

def por(campo, valor):
    campo.delete(0, "end")
    campo.insert(0, valor)

def modelo(texto):
    tarefa.delete("1.0", "end")
    tarefa.insert("1.0", texto)

topo = tk.Frame(app, bg=FUNDO)
topo.pack(fill="x")
ponto = tk.Canvas(topo, width=20, height=20, bg=FUNDO, highlightthickness=0)
ponto.pack(side="left")
bola = ponto.create_oval(5, 5, 15, 15, fill=ROXO, outline="")
tk.Label(topo, text="Vigília", bg=FUNDO, fg=TEXTO, font=("Segoe UI", 22, "bold")).pack(side="left", padx=6)
botao(topo, "Como conectar?", ajuda).pack(side="right")
rotulo("Jogo (escolha ou digite o nome)")
lista = ttk.Combobox(app, width=58, postcommand=atualizar_janelas)
lista.pack(fill="x")
rotulo("O que fazer")
tarefa = tk.Text(app, height=4, width=52, **CAMPO)
tarefa.pack(fill="x")
linha(("Olhar a tela", lambda: modelo("Olhe a tela e me diga o que vê, sem clicar.")),
      ("Pegar o trem", lambda: modelo("Pegue o próximo trem até: ")),
      ("Fazer missão", lambda: modelo("Complete a missão: ")))
rotulo("Quando (agora ou HH:MM)")
hora = tk.Entry(app, **CAMPO)
hora.insert(0, "agora")
hora.pack(fill="x", ipady=3)
linha(*[(h, lambda h=h: por(hora, h)) for h in ("agora", "02:00", "03:00", "12:00")])
rotulo("Tempo máximo (minutos)")
minutos = tk.Entry(app, **CAMPO)
minutos.insert(0, "60")
minutos.pack(fill="x", ipady=3)
rotulo("IA para o agendamento")
ia = ttk.Combobox(app, state="readonly", values=["Muse Code", "Claude Code"])
ia.current(0)
ia.pack(fill="x", pady=(0, 8))
botao(app, "▶  Agendar", agendar, ROXO, FUNDO).pack(fill="x", pady=2)
linha(("Parar", parar), ("Ver registro", ver_log))
linha(("Ligar no Claude Desktop", ligar_claude), ("Copiar configuração", copiar))
status = tk.StringVar(value="Pronta. Emergência: mouse no canto da tela.")
tk.Label(app, textvariable=status, bg=FUNDO, fg=ROXO, wraplength=400).pack(pady=8)
try:
    salvo = json.loads(PREFS.read_text(encoding="utf-8"))
    modelo(salvo["tarefa"])
    por(minutos, salvo["minutos"])
except (OSError, ValueError, KeyError):
    pass

def surgir(a=0.0):
    app.attributes("-alpha", min(a, 1.0))
    if a < 1:
        app.after(25, surgir, a + 0.08)

def pulsar(n=0):
    r = 3 + abs(n % 12 - 6) / 2
    ponto.coords(bola, 10 - r, 10 - r, 10 + r, 10 + r)
    ponto.itemconfig(bola, fill="#5dffa5" if inicio else ROXO)
    app.after(90, pulsar, n + 1)

app.protocol("WM_DELETE_WINDOW", lambda: (parar(), app.destroy()))
surgir()
pulsar()
relogio()
app.mainloop()
