import ctypes, datetime as dt, json, os, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from pathlib import Path
import math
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

def pastas_claude():
    """Instalação comum e a da Microsoft Store usam pastas diferentes."""
    loja = Path(os.getenv("LOCALAPPDATA", "")) / "Packages"
    achadas = [p / "LocalCache" / "Roaming" / "Claude" for p in loja.glob("Claude_*")]
    return [Path(os.environ["APPDATA"]) / "Claude", *achadas]

def gravar_conector(novo):
    try:
        for pasta in pastas_claude():
            arq = pasta / "claude_desktop_config.json"
            dados = json.loads(arq.read_text(encoding="utf-8-sig")) if arq.exists() else {}
            if arq.exists():
                shutil.copy(arq, arq.with_suffix(".backup.json"))
            dados.setdefault("mcpServers", {}).update(novo)
            pasta.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(dados, indent=2), encoding="utf-8")
        status.set("Gravado. Saia do Claude pela bandeja (perto do relógio) e abra de novo.")
    except (OSError, ValueError):
        status.set("Não consegui editar a configuração do Claude.")

def ligar_claude():
    if messagebox.askyesno("Claude Desktop", "Adicionar a Vigília ao Claude Desktop?"):
        gravar_conector(CONFIG["mcpServers"])

def novo_conector():
    n = simpledialog.askstring("Novo conector", "Nome do conector:")
    cmd = n and simpledialog.askstring("Novo conector", "Comando (ex.: npx):")
    if not cmd:
        return
    args = simpledialog.askstring("Novo conector", "Argumentos separados por espaço:") or ""
    if messagebox.askyesno("Atenção", f"Um conector roda programas no seu PC. Só adicione se confiar.\n\n{cmd} {args}"):
        gravar_conector({n: {"command": cmd, "args": args.split()}})

TUTORIAIS = {
    "Claude": "1. Clique em Ligar no Claude Desktop.\n2. Saia do Claude pela bandeja e abra de novo.\n3. Em uma conversa nova, peça: use a Vigília e olhe a tela do meu jogo.\n\nSe falhar, veja em %APPDATA%\\Claude\\logs o arquivo mcp-server-vigilia.log.",
    "Muse": "Use o Muse Code (o chat do site não alcança o seu PC).\n1. Copiar configuração.\n2. Cadastre como conector MCP local.\n3. muse login.",
    "ChatGPT": "O site do ChatGPT não se liga a um conector local como este. Uma extensão de navegador está nos planos, ainda não existe.",
    "Gemini": "O site do Gemini não se liga a este conector. Programas que aceitam MCP local podem usar Copiar configuração (não testado).",
}

def ajuda():
    painel = tk.Frame(app, bg=FUNDO)
    painel.place(relx=0, rely=1, relwidth=1, relheight=1)
    miolo = tk.Frame(painel, bg=FUNDO)
    miolo.pack(expand=True)
    tk.Label(miolo, text="Como conectar", bg=FUNDO, fg=TEXTO, font=("Segoe UI", 22, "bold")).pack(pady=(0, 16))
    barra = tk.Frame(miolo, bg=FUNDO)
    barra.pack()
    cartao = tk.Frame(miolo, bg=CARTAO, padx=28, pady=20)
    cartao.pack(pady=14)
    passos = tk.Frame(cartao, bg=CARTAO, width=520, height=230)
    passos.pack_propagate(False)
    passos.pack()
    abas = {}

    def mostrar(escolha):
        for nome_ia, b in abas.items():
            ativa = nome_ia == escolha
            b.config(bg=ROXO if ativa else CARTAO, fg=FUNDO if ativa else TEXTO)
        for w in passos.winfo_children():
            w.destroy()
        for linha_texto in TUTORIAIS[escolha].split("\n"):
            if linha_texto:
                tk.Label(passos, text=linha_texto, bg=CARTAO, fg=TEXTO, font=("Segoe UI", 11),
                         wraplength=500, justify="left", anchor="w").pack(fill="x", pady=4)

    for nome_ia in TUTORIAIS:
        abas[nome_ia] = tk.Button(barra, text=nome_ia, relief="flat", cursor="hand2", width=11, pady=6,
                                  font=("Segoe UI", 10, "bold"), command=lambda n=nome_ia: mostrar(n))
        abas[nome_ia].pack(side="left", padx=3)

    def deslizar(y, alvo, fim=None):
        painel.place_configure(rely=y)
        if abs(y - alvo) > 0.01:
            app.after(15, deslizar, y + (alvo - y) * 0.25, alvo, fim)
        else:
            painel.place_configure(rely=alvo)
            if fim:
                fim()

    tk.Button(miolo, text="← Voltar", relief="flat", cursor="hand2", bg=CARTAO, fg=TEXTO, padx=24, pady=6,
              font=("Segoe UI", 10, "bold"), command=lambda: deslizar(0, 1, painel.destroy)).pack()
    mostrar("Claude")
    deslizar(1, 0)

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

def pastas_claude():
    """Instalação comum e a da Microsoft Store usam pastas diferentes."""
    loja = Path(os.getenv("LOCALAPPDATA", "")) / "Packages"
    achadas = [p / "LocalCache" / "Roaming" / "Claude" for p in loja.glob("Claude_*")]
    return [Path(os.environ["APPDATA"]) / "Claude", *achadas]

def gravar_conector(novo):
    try:
        for pasta in pastas_claude():
            arq = pasta / "claude_desktop_config.json"
            dados = json.loads(arq.read_text(encoding="utf-8-sig")) if arq.exists() else {}
            if arq.exists():
                shutil.copy(arq, arq.with_suffix(".backup.json"))
            dados.setdefault("mcpServers", {}).update(novo)
            pasta.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(dados, indent=2), encoding="utf-8")
        status.set("Gravado. Saia do Claude pela bandeja (perto do relógio) e abra de novo.")
    except (OSError, ValueError):
        status.set("Não consegui editar a configuração do Claude.")

def ligar_claude():
    if messagebox.askyesno("Claude Desktop", "Adicionar a Vigília ao Claude Desktop?"):
        gravar_conector(CONFIG["mcpServers"])

def novo_conector():
    n = simpledialog.askstring("Novo conector", "Nome do conector:")
    cmd = n and simpledialog.askstring("Novo conector", "Comando (ex.: npx):")
    if not cmd:
        return
    args = simpledialog.askstring("Novo conector", "Argumentos separados por espaço:") or ""
    if messagebox.askyesno("Atenção", f"Um conector roda programas no seu PC. Só adicione se confiar.\n\n{cmd} {args}"):
        gravar_conector({n: {"command": cmd, "args": args.split()}})

TUTORIAIS = {
    "Claude": "1. Clique em Ligar no Claude Desktop.\n2. Saia do Claude pela bandeja e abra de novo.\n3. Em uma conversa nova, peça: use a Vigília e olhe a tela do meu jogo.\n\nSe falhar, veja em %APPDATA%\\Claude\\logs o arquivo mcp-server-vigilia.log.",
    "Muse": "Use o Muse Code (o chat do site não alcança o seu PC).\n1. Copiar configuração.\n2. Cadastre como conector MCP local.\n3. muse login.",
    "ChatGPT": "O site do ChatGPT não se liga a um conector local como este. Uma extensão de navegador está nos planos, ainda não existe.",
    "Gemini": "O site do Gemini não se liga a este conector. Programas que aceitam MCP local podem usar Copiar configuração (não testado).",
}

def ajuda():
    j = tk.Toplevel(app, bg=FUNDO, padx=16, pady=16)
    j.title("Como conectar")
    abas = ttk.Notebook(j)
    abas.pack()
    for ia_nome, texto in TUTORIAIS.items():
        abas.add(tk.Label(abas, text=texto, bg=CARTAO, fg=TEXTO, wraplength=420, justify="left",
                          padx=16, pady=16, width=55, height=10, anchor="nw"), text=ia_nome)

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
    global proc, inicio
    if ia_atual == "Lembrete (grátis)":
        app.clipboard_clear()
        app.clipboard_append(pedido)
        app.deiconify()
        app.bell()
        inicio = None
        acordado(False)
        status.set("Hora! Pedido copiado: cole no seu chat (Ctrl+V).")
        return messagebox.showinfo("Vigília", status.get())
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
    tk.Label(pai, text=texto, bg=FUNDO, fg=TEXTO, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 2))

def botao(pai, texto, acao, cor=CARTAO, letra=TEXTO):
    b = tk.Button(pai, text=texto, command=acao, bg=cor, fg=letra, relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), pady=5, padx=8)
    b.bind("<Enter>", lambda e: b.config(bg="#b9afff", fg=FUNDO))
    b.bind("<Leave>", lambda e: b.config(bg=cor, fg=letra))
    return b

def linha(*itens):
    q = tk.Frame(pai, bg=FUNDO)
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
ponto = tk.Canvas(topo, width=56, height=56, bg=FUNDO, highlightthickness=0)
ponto.pack(side="left")
folha = ponto.create_polygon([0] * 6, smooth=True, outline="")
talo = ponto.create_line(0, 0, 0, 0, fill="#d8ffe8", width=2)
tk.Label(topo, text="Vigília", bg=FUNDO, fg=TEXTO, font=("Segoe UI", 22, "bold")).pack(side="left", padx=6)
botao(topo, "Como conectar?", ajuda).pack(side="right")
meio = tk.Frame(app, bg=FUNDO)
meio.pack(expand=True)
esq, dire = tk.Frame(meio, bg=FUNDO), tk.Frame(meio, bg=FUNDO)
esq.pack(side="left", anchor="n", padx=20)
dire.pack(side="left", anchor="n", padx=20)
pai = esq
rotulo("Jogo (escolha ou digite o nome)")
lista = ttk.Combobox(pai, width=58, postcommand=atualizar_janelas)
lista.pack(fill="x")
rotulo("O que fazer")
tarefa = tk.Text(pai, height=4, width=52, **CAMPO)
tarefa.pack(fill="x")
linha(("Olhar a tela", lambda: modelo("Olhe a tela e me diga o que vê, sem clicar.")),
      ("Pegar o trem", lambda: modelo("Pegue o próximo trem até: ")),
      ("Fazer missão", lambda: modelo("Complete a missão: ")))
rotulo("Quando (agora ou HH:MM)")
hora = tk.Entry(pai, **CAMPO)
hora.insert(0, "agora")
hora.pack(fill="x", ipady=3)
linha(*[(h, lambda h=h: por(hora, h)) for h in ("agora", "02:00", "03:00", "12:00")])
rotulo("Tempo máximo (minutos)")
minutos = tk.Entry(pai, **CAMPO)
minutos.insert(0, "60")
minutos.pack(fill="x", ipady=3)
pai = dire
rotulo("Na hora marcada, usar")
ia = ttk.Combobox(pai, state="readonly", values=["Lembrete (grátis)", "Muse Code", "Claude Code"])
ia.current(0)
ia.pack(fill="x", pady=(0, 8))
botao(pai, "▶  Agendar", agendar, ROXO, FUNDO).pack(fill="x", pady=2)
linha(("Parar", parar), ("Ver registro", ver_log))
rotulo("Conectores")
linha(("Ligar no Claude Desktop", ligar_claude), ("Copiar configuração", copiar))
linha(("+ Adicionar outro conector", novo_conector))
status = tk.StringVar(value="Pronta. Emergência: mouse no canto da tela.")
tk.Label(dire, textvariable=status, bg=FUNDO, fg=ROXO, wraplength=400).pack(pady=8)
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

def balancar(n=0):
    ang = math.sin(n / 12) * 0.35 + 0.6
    def p(x, y):
        return (28 + x * math.cos(ang) - y * math.sin(ang), 30 + x * math.sin(ang) + y * math.cos(ang))
    forma = [(0, -24), (13, -10), (12, 6), (0, 17), (0, 17), (-12, 6), (-13, -10), (0, -24)]
    ponto.coords(folha, *[v for q in forma for v in p(*q)])
    ponto.itemconfig(folha, fill="#5dffa5" if inicio else "#3fcf86")
    ponto.coords(talo, *p(0, -16), *p(0, 24))
    app.after(40, balancar, n + 1)

app.protocol("WM_DELETE_WINDOW", lambda: (parar(), app.destroy()))
surgir()
balancar()
app.state("zoomed")
relogio()
app.mainloop()
