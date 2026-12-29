"""Vigília — app simples: você escolhe a pasta e o jogo, a IA faz o resto.

Fluxo: criar uma pasta com os atalhos dos jogos -> escolher a pasta aqui ->
clicar no jogo -> abrir o Claude e pedir "usa a Vigília e joga pra mim".
O conector (servidor.py, via --conector) lê jogo_selecionado.json, abre o
jogo e joga com mouse humano roxo. Conversa e comandos são no Claude mesmo.
"""
import ctypes, datetime as dt, json, math, os, re, shutil, sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path
import unicodedata

CONGELADO = getattr(sys, "frozen", False)
PASTA = Path(sys.executable if CONGELADO else __file__).parent
AQUI = Path(getattr(sys, "_MEIPASS", PASTA))
DADOS = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia"
DADOS.mkdir(parents=True, exist_ok=True)
ACEITE = DADOS / "termos_v2"
PREFS = DADOS / "preferencias.json"
SELECAO = DADOS / "jogo_selecionado.json"  # a IA lê daqui qual jogo abrir

def _registrar_erro(tipo, valor, tb):
    import traceback
    texto = "".join(traceback.format_exception(tipo, valor, tb))
    try:
        (DADOS / "erro.log").write_text(
            f"[{dt.datetime.now():%d/%m/%Y %H:%M:%S}]\n{texto}", encoding="utf-8")
    except Exception:
        pass
    try:
        raiz = tk.Tk(); raiz.withdraw()
        messagebox.showerror("Vigília — erro ao abrir",
            "A Vigília encontrou um erro e não conseguiu abrir.\n\n"
            f"{tipo.__name__}: {valor}\n\n"
            "Detalhes salvos em %APPDATA%\\Vigilia\\erro.log")
        raiz.destroy()
    except Exception:
        pass
sys.excepthook = _registrar_erro

FUNDO = "#0b0d1c"; CARTAO = "#171a30"; CARTAO2 = "#1e2242"; CAMPO_BG = "#101328"
TEXTO = "#f2f2ff"; MUTED = "#a3a7cf"; ROXO = "#8b7bff"; ROXO_CLARO = "#b9afff"
VERDE = "#43e08a"; VERMELHO = "#ff6473"; AMARELO = "#ffb84d"; BORDA = "#2c3060"

CONECTOR = ({"command": sys.executable, "args": ["--conector"]} if CONGELADO
            else {"command": sys.executable, "args": [str(PASTA / "app.py"), "--conector"]})
CONFIG = {"mcpServers": {"vigilia": {**CONECTOR, "env": {"LIMITE_MINUTOS": "480"}}}}
if "--conector" in sys.argv:
    import servidor
    servidor.mcp.run()
    sys.exit()

EXTENSOES_JOGO = {".lnk", ".exe", ".bat", ".cmd", ".url"}
jogo_arquivo = ""   # caminho do atalho/executável escolhido
jogo_nome = ""
_save_job = None

# ---------- termos ----------
def termos():
    """Mostra os termos uma única vez. Recusou, o app fecha."""
    if ACEITE.exists():
        return True
    j = tk.Tk()
    j.title("Vigília - Termos de uso")
    j.configure(bg=FUNDO, padx=24, pady=20)
    tk.Label(j, text="Termos de uso", bg=FUNDO, fg=TEXTO,
             font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 10))
    caixa = tk.Text(j, width=64, height=20, wrap="word", bg=CARTAO, fg=TEXTO,
                    relief="flat", padx=14, pady=12, font=("Segoe UI", 10))
    try:
        texto_termos = (AQUI / "TERMOS.md").read_text(encoding="utf-8")
    except OSError:
        texto_termos = ("Termos de uso da Vigilia: bots em jogos online podem "
                        "causar banimento. Use por sua conta e risco.")
    caixa.insert("1.0", texto_termos.replace("**", "").replace("# ", ""))
    caixa.config(state="disabled")
    caixa.pack()
    li, ok = tk.BooleanVar(), []
    aceitar = tk.Button(j, text="Aceitar e abrir", state="disabled", bg=ROXO, fg=FUNDO,
                        relief="flat", pady=8, font=("Segoe UI", 10, "bold"), cursor="hand2",
                        command=lambda: (ACEITE.write_text("aceito", encoding="utf-8"),
                                         ok.append(1), j.destroy()))
    tk.Checkbutton(j, text="Li e concordo com os termos", variable=li, bg=FUNDO, fg=TEXTO,
                   selectcolor=CARTAO, activebackground=FUNDO, activeforeground=TEXTO,
                   font=("Segoe UI", 10),
                   command=lambda: aceitar.config(state="normal" if li.get() else "disabled")).pack(pady=10)
    aceitar.pack(fill="x")
    tk.Button(j, text="Recusar e fechar", command=j.destroy, bg=CARTAO, fg=TEXTO,
              relief="flat", pady=6, cursor="hand2").pack(fill="x", pady=4)
    j.mainloop()
    return bool(ok)

# ---------- pasta de jogos ----------
def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto).lower())
                   if not unicodedata.combining(c))

def resolver_pasta(texto):
    """Aceita caminho completo ou só o nome da pasta (procura nos lugares comuns)."""
    texto = os.path.expandvars(str(texto).strip().strip('"'))
    if not texto:
        return None
    p = Path(texto).expanduser()
    if p.is_dir():
        return p
    alvo = normalizar(texto)
    bases = [Path.home(), Path.home() / "Desktop", Path.home() / "Área de Trabalho",
             Path.home() / "Documents", Path.home() / "Documentos",
             Path.home() / "Downloads", PASTA]
    for base in bases:
        try:
            if not base.is_dir():
                continue
            for filho in base.iterdir():
                if filho.is_dir() and normalizar(filho.name) == alvo:
                    return filho
        except OSError:
            continue
    return None

def listar_jogos_pasta(pasta):
    jogos = []
    try:
        itens = sorted(pasta.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return jogos
    for item in itens:
        try:
            if item.is_file() and item.suffix.lower() in EXTENSOES_JOGO:
                jogos.append({"nome": item.stem, "caminho": str(item),
                              "tipo": item.suffix.lower().lstrip(".").upper()})
        except OSError:
            continue
    return jogos

CORES_ICONE = ["#8b7bff", "#3fd0c9", "#ff7ba9", "#ffb84d",
               "#5dffa5", "#6db3ff", "#ff8a5c", "#c792ff"]

def desenhar_icone(canvas, texto, bg):
    cor = CORES_ICONE[sum(normalizar(texto).encode()) % len(CORES_ICONE)]
    canvas.delete("all")
    canvas.configure(bg=bg)
    canvas.create_oval(2, 2, 34, 34, fill=cor, outline="")
    canvas.create_text(18, 18, text=(normalizar(texto).strip()[:1] or "?").upper(),
                       fill="#0b0d1c", font=("Segoe UI", 13, "bold"))

def gravar_selecao():
    """Deixa o jogo escolhido pronto pra IA ler pelo conector."""
    pasta = resolver_pasta(pasta_entry.get())
    dados = {"pasta": str(pasta) if pasta else pasta_entry.get().strip(),
             "jogo": jogo_nome, "caminho": jogo_arquivo,
             "escolhido_em": dt.datetime.now().isoformat(timespec="seconds")}
    try:
        tmp = SELECAO.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SELECAO)
    except OSError:
        pass
    salvar_prefs()

def selecionar_arquivo(jogo):
    global jogo_arquivo, jogo_nome
    jogo_arquivo, jogo_nome = jogo["caminho"], jogo["nome"]
    gravar_selecao()
    mostrar_jogos_pasta()
    atualizar_pronto()

def mostrar_jogos_pasta(*_):
    try:
        caixa = caixa_jogos
    except NameError:
        return
    for w in caixa.winfo_children():
        w.destroy()
    texto = pasta_entry.get().strip()
    if not texto:
        tk.Label(caixa, text="Crie uma pasta com o nome que quiser, coloque dentro os "
                             "atalhos dos jogos que a IA vai upar pra você, e "
                             "escolha a pasta aqui em cima.",
                 bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 10),
                 wraplength=560, justify="left").pack(anchor="w", pady=4)
        return
    pasta = resolver_pasta(texto)
    if pasta is None:
        tk.Label(caixa, text="⚠ Pasta não encontrada. Confira o nome ou clique em "
                             "“Escolher pasta” pra apontar direto.",
                 bg=caixa["bg"], fg=AMARELO, font=("Segoe UI", 10),
                 wraplength=560, justify="left").pack(anchor="w", pady=4)
        return
    jogos = listar_jogos_pasta(pasta)
    if not jogos:
        tk.Label(caixa, text=f"Pasta “{pasta.name}” achada, mas está vazia de jogos. "
                             "Coloque atalhos (.lnk) ou executáveis (.exe) dentro dela.",
                 bg=caixa["bg"], fg=AMARELO, font=("Segoe UI", 10),
                 wraplength=560, justify="left").pack(anchor="w", pady=4)
        return
    tk.Label(caixa, text=f"Pasta “{pasta.name}” — {len(jogos)} jogo(s). Clique pra escolher:",
             bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(2, 4))
    for jogo in jogos:
        escolhido = jogo["caminho"] == jogo_arquivo
        fundo = CARTAO2 if escolhido else caixa["bg"]
        linha_r = tk.Frame(caixa, bg=fundo, cursor="hand2",
                           highlightbackground=VERDE if escolhido else BORDA,
                           highlightthickness=1 if escolhido else 0)
        linha_r.pack(fill="x", pady=2)
        icone = tk.Canvas(linha_r, width=36, height=36, bg=fundo, highlightthickness=0)
        icone.pack(side="left", padx=6, pady=3)
        desenhar_icone(icone, jogo["nome"], fundo)
        rot = tk.Label(linha_r, text=jogo["nome"], bg=fundo, fg=TEXTO,
                       font=("Segoe UI", 11, "bold" if escolhido else "normal"), anchor="w")
        rot.pack(side="left", fill="x", expand=True)
        tipo = tk.Label(linha_r, text=("✔ escolhido" if escolhido else jogo["tipo"]),
                        bg=fundo, fg=VERDE if escolhido else MUTED,
                        font=("Segoe UI", 9, "bold"))
        tipo.pack(side="right", padx=10)
        for w in (linha_r, icone, rot, tipo):
            w.bind("<Button-1>", lambda e, j=jogo: selecionar_arquivo(j))

def escolher_pasta():
    inicial = resolver_pasta(pasta_entry.get()) or Path.home()
    escolhida = filedialog.askdirectory(title="Escolha a pasta com os jogos",
                                        initialdir=str(inicial))
    if escolhida:
        pasta_entry.delete(0, "end")
        pasta_entry.insert(0, escolhida)
        mostrar_jogos_pasta()
        gravar_selecao()

# ---------- conexão com a IA ----------
def pastas_claude():
    loja = Path(os.getenv("LOCALAPPDATA", "")) / "Packages"
    try:
        achadas = [p / "LocalCache" / "Roaming" / "Claude" for p in loja.glob("Claude_*")]
    except OSError:
        achadas = []
    return [Path(os.environ.get("APPDATA", "")) / "Claude", *achadas]

def claude_desktop_conectado():
    """True se a config do Claude Desktop tem a vigilia apontando pra um exe que existe."""
    for pasta in pastas_claude():
        arq = pasta / "claude_desktop_config.json"
        try:
            dados = json.loads(arq.read_text(encoding="utf-8-sig"))
            conf = dados.get("mcpServers", {}).get("vigilia", {})
            comando = conf.get("command", "")
            if comando and Path(comando).exists():
                return True
            if comando:
                return False  # gravado, mas o exe mudou de lugar
        except (OSError, ValueError):
            continue
    return False

def verificar_conexao():
    """Retorna (estado, titulo, detalhe). estado: ok | erro."""
    desktop_ok = claude_desktop_conectado()
    muse_exe = shutil.which("muse")
    claude_exe = shutil.which("claude")
    linhas = [
        f"{'✔' if desktop_ok else '✘'} Claude Desktop: "
        + ("conector Vigília gravado" if desktop_ok else "conector não gravado ainda"),
        f"{'✔' if muse_exe else '✘'} Muse Code: "
        + ("instalado" if muse_exe else "não encontrado neste PC"),
        f"{'✔' if claude_exe else '✘'} Claude Code: "
        + ("instalado" if claude_exe else "não encontrado neste PC"),
    ]
    detalhe = "\n".join(linhas)
    if desktop_ok:
        return "ok", "IA conectada: Claude Desktop", detalhe
    if muse_exe:
        return "ok", "IA conectada: Muse Code", detalhe
    if claude_exe:
        return "ok", "IA conectada: Claude Code", detalhe
    return "erro", "IA não conectada", detalhe + \
        "\nClique em “Ligar no Claude Desktop” pra conectar."

def atualizar_status_conexao(*_):
    try:
        estado, titulo, detalhe = verificar_conexao()
        cor = VERDE if estado == "ok" else VERMELHO
        ponto_conexao.delete("all")
        ponto_conexao.create_oval(3, 3, 21, 21, fill=cor, outline="")
        rotulo_conexao.config(text=titulo, fg=cor)
        detalhe_conexao.config(text=detalhe)
    except (NameError, tk.TclError):
        pass
    atualizar_pronto()

def atualizar_pronto():
    """Resumo final: jogo escolhido + IA conectada = só pedir no Claude."""
    try:
        estado, _, _ = verificar_conexao()
    except Exception:
        estado = "erro"
    try:
        if jogo_nome and estado == "ok":
            rotulo_pronto.config(
                text=f"✔ Pronto! Jogo escolhido: {jogo_nome}\n"
                     "Agora abre o Claude e pede: “usa a Vigília e joga pra mim”.",
                fg=VERDE)
        elif jogo_nome:
            rotulo_pronto.config(
                text=f"Jogo escolhido: {jogo_nome}\n"
                     "Falta conectar a IA aqui do lado (Ligar no Claude Desktop).",
                fg=AMARELO)
        elif estado == "ok":
            rotulo_pronto.config(
                text="IA conectada ✔\nAgora escolhe a pasta e clica num jogo da lista.",
                fg=AMARELO)
        else:
            rotulo_pronto.config(
                text="1. Escolhe a pasta e o jogo.  2. Liga a IA.  "
                     "3. Pede no Claude: “usa a Vigília e joga pra mim”.",
                fg=MUTED)
    except (NameError, tk.TclError):
        pass

def copiar():
    app.clipboard_clear()
    app.clipboard_append(json.dumps(CONFIG, indent=2))
    status.set("Configuração copiada. Cole nos conectores MCP locais da sua IA.")
    atualizar_status_conexao()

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
        status.set("✔ Conector gravado no Claude Desktop. Saia do Claude pela bandeja "
                   "(perto do relógio) e abra de novo pra ele enxergar a Vigília.")
    except (OSError, ValueError):
        status.set("Não consegui editar a configuração do Claude.")
    atualizar_status_conexao()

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

def ver_log():
    arq = DADOS / "vigilia.log"
    if arq.exists():
        os.startfile(arq)
    else:
        status.set("Ainda não há registro.")

# ---------- tutorial na mesma tela ----------
TUTORIAIS = {
    "Como usar": "1. Crie uma pasta com o nome que quiser e coloque dentro os atalhos "
                 "dos jogos que a IA vai upar pra você.\n"
                 "2. Aqui no app, clique em Escolher pasta e aponte pra ela.\n"
                 "3. Clique no jogo da lista.\n"
                 "4. Abra o Claude e peça: “usa a Vigília e joga pra mim”.\n\n"
                 "A IA abre o jogo sozinha. O mouse roxo é pequeno, só aparece "
                 "enquanto ela clica (cliques atravessam ele) e some se você "
                 "mexer o seu mouse. A barrinha no topo só aparece enquanto "
                 "a IA age, com Assumir/Devolver/Parar.\n\n"
                 "SEGUNDO PLANO: se você for usar o PC pra outra coisa, "
                 "deixe a janela do jogo visível do lado. A IA tenta jogar "
                 "sem roubar seu mouse, mas muitos jogos ignoram clique em "
                 "segundo plano — se não rolar, ela pausa e avisa, sem "
                 "forçar. Pra parar na hora: mouse num canto da tela.",
    "Claude": "1. Clique em Ligar no Claude Desktop.\n"
              "2. Saia do Claude pela bandeja (perto do relógio) e abra de novo.\n"
              "3. Numa conversa nova, peça: usa a Vigília e joga pra mim.\n\n"
              "Se falhar, veja em %APPDATA%\\Claude\\logs o arquivo mcp-server-vigilia.log.",
    "Muse": "Use o Muse Code (o chat do site não alcança o seu PC).\n"
            "1. Copiar configuração.\n2. Cadastre como conector MCP local.\n3. muse login.",
    "Outras IAs": "ChatGPT e Gemini (site) não se ligam a um conector local como este.\n"
                  "Programas que aceitam MCP local podem usar Copiar configuração (não testado).",
}

def ajuda():
    painel = tk.Frame(app, bg=FUNDO)
    painel.place(relx=0, rely=1, relwidth=1, relheight=1)
    miolo = tk.Frame(painel, bg=FUNDO)
    miolo.pack(expand=True)
    tk.Label(miolo, text="Como usar a Vigília", bg=FUNDO, fg=TEXTO,
             font=("Segoe UI", 24, "bold")).pack(pady=(0, 16))
    barra = tk.Frame(miolo, bg=FUNDO)
    barra.pack()
    cartao = tk.Frame(miolo, bg=CARTAO, padx=28, pady=20,
                      highlightbackground=BORDA, highlightthickness=1)
    cartao.pack(pady=14)
    passos = tk.Frame(cartao, bg=CARTAO, width=560, height=250)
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
                tk.Label(passos, text=linha_texto, bg=CARTAO, fg=TEXTO,
                         font=("Segoe UI", 11), wraplength=530, justify="left",
                         anchor="w").pack(fill="x", pady=4)

    for nome_ia in TUTORIAIS:
        abas[nome_ia] = tk.Button(barra, text=nome_ia, relief="flat", cursor="hand2",
                                  width=13, pady=7, font=("Segoe UI", 10, "bold"),
                                  command=lambda n=nome_ia: mostrar(n))
        abas[nome_ia].pack(side="left", padx=3)

    def deslizar(y, alvo, fim=None):
        painel.place_configure(rely=y)
        if abs(y - alvo) > 0.01:
            app.after(15, deslizar, y + (alvo - y) * 0.25, alvo, fim)
        else:
            painel.place_configure(rely=alvo)
            if fim:
                fim()

    tk.Button(miolo, text="← Voltar", relief="flat", cursor="hand2", bg=CARTAO, fg=TEXTO,
              padx=26, pady=7, font=("Segoe UI", 10, "bold"),
              command=lambda: deslizar(0, 1, painel.destroy)).pack()
    mostrar("Como usar")
    deslizar(1, 0)

# ---------- preferências (pasta e jogo lembrados) ----------
def salvar_prefs():
    try:
        dados = {"pasta": pasta_entry.get(), "jogo_arquivo": jogo_arquivo,
                 "jogo_nome": jogo_nome}
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PREFS)
    except (OSError, NameError):
        pass

def agendar_salvar(*_):
    global _save_job
    if _save_job:
        app.after_cancel(_save_job)
    _save_job = app.after(600, gravar_selecao)

# ---------- peças da tela ----------
def cartao(pai, titulo, subtitulo=""):
    q = tk.Frame(pai, bg=CARTAO, padx=20, pady=16,
                 highlightbackground=BORDA, highlightthickness=1)
    q.pack(fill="x", pady=7)
    tk.Label(q, text=titulo, bg=CARTAO, fg=TEXTO,
             font=("Segoe UI", 14, "bold")).pack(anchor="w")
    if subtitulo:
        tk.Label(q, text=subtitulo, bg=CARTAO, fg=MUTED, font=("Segoe UI", 10),
                 wraplength=600, justify="left").pack(anchor="w", pady=(3, 8))
    return q

def botao(pai, texto, acao, cor=CARTAO2, letra=TEXTO, fonte=10):
    b = tk.Button(pai, text=texto, command=acao, bg=cor, fg=letra, relief="flat",
                  cursor="hand2", font=("Segoe UI", fonte, "bold"), pady=8, padx=10)
    b.bind("<Enter>", lambda e: b.config(bg=ROXO_CLARO, fg=FUNDO))
    b.bind("<Leave>", lambda e: b.config(bg=cor, fg=letra))
    return b

def linha(pai, *itens):
    q = tk.Frame(pai, bg=pai["bg"])
    q.pack(fill="x", pady=3)
    for texto, acao in itens:
        botao(q, texto, acao).pack(side="left", expand=True, fill="x", padx=2)
    return q

# ---------- tela principal ----------
if not termos():
    sys.exit()

app = tk.Tk()
app.title("Vigília")
app.configure(bg=FUNDO)
app.geometry("1180x760")
app.minsize(860, 560)
try:
    app.state("zoomed")
except Exception:
    pass

estilo = ttk.Style()
try:
    estilo.theme_use("clam")
except Exception:
    pass
estilo.configure("Vertical.TScrollbar", background=CARTAO2, troughcolor=FUNDO,
                 arrowcolor=MUTED, bordercolor=FUNDO)
CAMPO = dict(bg=CAMPO_BG, fg=TEXTO, insertbackground=TEXTO, relief="flat",
             font=("Segoe UI", 11), highlightbackground=BORDA, highlightthickness=1)

# topo fixo: pena + título + tutorial
topo = tk.Frame(app, bg=FUNDO, padx=26, pady=12)
topo.pack(fill="x")
pena = tk.Canvas(topo, width=56, height=56, bg=FUNDO, highlightthickness=0)
pena.pack(side="left")
folha = pena.create_polygon([0] * 6, smooth=True, outline="")
talo = pena.create_line(0, 0, 0, 0, fill="#d8ffe8", width=2)
titulo_q = tk.Frame(topo, bg=FUNDO)
titulo_q.pack(side="left", padx=8)
tk.Label(titulo_q, text="Vigília", bg=FUNDO, fg=TEXTO,
         font=("Segoe UI", 26, "bold")).pack(anchor="w")
tk.Label(titulo_q, text="você escolhe o jogo, a IA faz o resto", bg=FUNDO, fg=MUTED,
         font=("Segoe UI", 11)).pack(anchor="w")
botao(topo, "Como usar?", ajuda).pack(side="right")
tk.Frame(app, bg=ROXO, height=2).pack(fill="x", padx=26)

# status fixo embaixo
status = tk.StringVar(value="Escolhe a pasta e o jogo — o resto é com a IA no Claude. "
                            "Emergência: mouse no canto da tela.")
tk.Label(app, textvariable=status, bg=FUNDO, fg=ROXO_CLARO,
         font=("Segoe UI", 10), wraplength=1100).pack(side="bottom", pady=10)

# miolo com rolagem
miolo_q = tk.Frame(app, bg=FUNDO)
miolo_q.pack(fill="both", expand=True, padx=26, pady=8)
rolagem = ttk.Scrollbar(miolo_q, orient="vertical")
rolagem.pack(side="right", fill="y")
tela = tk.Canvas(miolo_q, bg=FUNDO, highlightthickness=0,
                 yscrollcommand=rolagem.set)
tela.pack(side="left", fill="both", expand=True)
rolagem.config(command=tela.yview)
conteudo = tk.Frame(tela, bg=FUNDO)
janela_conteudo = tela.create_window((0, 0), window=conteudo, anchor="nw")

def _ajustar_rolagem(_evento=None):
    tela.configure(scrollregion=tela.bbox("all"))
    tela.itemconfig(janela_conteudo, width=tela.winfo_width())
conteudo.bind("<Configure>", _ajustar_rolagem)
tela.bind("<Configure>", _ajustar_rolagem)

def _rolar_com_roda(evento):
    # nas caixas de texto a roda rola o texto delas, não a tela
    if isinstance(evento.widget, tk.Text):
        return
    tela.yview_scroll(int(-evento.delta / 120) or (-1 if evento.delta > 0 else 1), "units")
app.bind_all("<MouseWheel>", _rolar_com_roda)

colunas = tk.Frame(conteudo, bg=FUNDO)
colunas.pack(fill="both", expand=True)
esq = tk.Frame(colunas, bg=FUNDO)
esq.pack(side="left", fill="both", expand=True, padx=(0, 10), anchor="n")
dire = tk.Frame(colunas, bg=FUNDO, width=430)
dire.pack(side="left", fill="y", padx=(10, 0), anchor="n")
dire.pack_propagate(False)

# 1 · pasta de jogos
c1 = cartao(esq, "1 · Pasta de jogos",
            "Crie uma pasta com o nome que quiser, coloque dentro os atalhos dos "
            "jogos que a IA vai upar pra você, e escolha a pasta aqui.")
linha_pasta = tk.Frame(c1, bg=CARTAO)
linha_pasta.pack(fill="x")
pasta_entry = tk.Entry(linha_pasta, **CAMPO)
pasta_entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 6))
botao(linha_pasta, "📁 Escolher pasta", escolher_pasta, ROXO, FUNDO).pack(side="left", padx=2)
botao(linha_pasta, "↻ Atualizar", mostrar_jogos_pasta).pack(side="left", padx=2)
pasta_entry.bind("<KeyRelease>", lambda e: (mostrar_jogos_pasta(), agendar_salvar()))
caixa_jogos = tk.Frame(c1, bg=CARTAO)
caixa_jogos.pack(fill="x", pady=(10, 0))

# 2 · pronto
c2 = cartao(esq, "2 · Pronto pra IA")
rotulo_pronto = tk.Label(c2, text="", bg=CARTAO, fg=MUTED, font=("Segoe UI", 12, "bold"),
                         wraplength=600, justify="left")
rotulo_pronto.pack(anchor="w", pady=4)
tk.Label(c2, text="A conversa é no Claude mesmo: pede o que quer (farm, missão, "
                  "upar nível…) e a IA abre o jogo escolhido e faz. O mouse "
                  "roxo é pequeno, só aparece enquanto ela clica e some se "
                  "você mexer o seu. A barrinha no topo aparece só enquanto "
                  "ela age (Assumir/Devolver/Parar + tempo).\n"
                  "Quer usar o PC pra outra coisa? Deixe o jogo visível do "
                  "lado: a IA tenta sem roubar seu mouse, mas muitos jogos "
                  "ignoram clique em segundo plano — aí ela pausa e avisa. "
                  "Pra parar na hora, joga o mouse num canto da tela.",
         bg=CARTAO, fg=MUTED, font=("Segoe UI", 10),
         wraplength=600, justify="left").pack(anchor="w", pady=(2, 4))

# conexão com a IA
c3 = cartao(dire, "Conexão com a IA")
linha_status = tk.Frame(c3, bg=CARTAO)
linha_status.pack(fill="x")
ponto_conexao = tk.Canvas(linha_status, width=24, height=24, bg=CARTAO,
                          highlightthickness=0)
ponto_conexao.pack(side="left")
rotulo_conexao = tk.Label(linha_status, text="Verificando…", bg=CARTAO, fg=MUTED,
                          font=("Segoe UI", 12, "bold"))
rotulo_conexao.pack(side="left", padx=6)
detalhe_conexao = tk.Label(c3, text="", bg=CARTAO, fg=MUTED, font=("Segoe UI", 10),
                           justify="left", anchor="w")
detalhe_conexao.pack(fill="x", pady=(8, 4))
botao(c3, "🔍 Testar conexão de novo", atualizar_status_conexao).pack(fill="x", pady=3)
linha(c3, ("Ligar no Claude Desktop", ligar_claude),
      ("Copiar configuração", copiar))
linha(c3, ("+ Adicionar outro conector", novo_conector), ("Ver registro", ver_log))

# restaura pasta/jogo lembrados
try:
    salvo = json.loads(PREFS.read_text(encoding="utf-8"))
    if salvo.get("pasta"):
        pasta_entry.insert(0, salvo["pasta"])
    if salvo.get("jogo_arquivo") and Path(salvo["jogo_arquivo"]).exists():
        jogo_arquivo = salvo["jogo_arquivo"]
        jogo_nome = salvo.get("jogo_nome", "")
except (OSError, ValueError):
    pass

mostrar_jogos_pasta()
atualizar_status_conexao()
if jogo_nome:
    gravar_selecao()
    atualizar_pronto()

# pena animada (enfeite blindado: nunca derruba o app)
def balancar(n=0):
    try:
        ang = math.sin(n / 12) * 0.35 + 0.6
        def p(x, y):
            return (28 + x * math.cos(ang) - y * math.sin(ang),
                    30 + x * math.sin(ang) + y * math.cos(ang))
        forma = [(0, -24), (13, -10), (12, 6), (0, 17), (0, 17),
                 (-12, 6), (-13, -10), (0, -24)]
        pena.coords(folha, *[v for q in forma for v in p(*q)])
        pena.itemconfig(folha, fill="#3fcf86")
        pena.coords(talo, *p(0, -16), *p(0, 24))
    except Exception:
        pass
    app.after(40, balancar, n + 1)

def alternar_tela_cheia(_evento=None):
    try:
        app.attributes("-fullscreen", not app.attributes("-fullscreen"))
    except Exception:
        pass
app.bind("<F11>", alternar_tela_cheia)
app.bind("<Escape>", lambda e: app.attributes("-fullscreen", False))

balancar()
app.mainloop()
