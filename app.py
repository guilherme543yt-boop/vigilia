import ctypes, datetime as dt, json, os, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path
import math, unicodedata
import pygetwindow as gw

CONGELADO = getattr(sys, "frozen", False)
PASTA = Path(sys.executable if CONGELADO else __file__).parent
AQUI = Path(getattr(sys, "_MEIPASS", PASTA))
DADOS = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia"
DADOS.mkdir(parents=True, exist_ok=True)
ACEITE, PREFS = DADOS / "termos_v2", DADOS / "preferencias.json"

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

FUNDO = "#0b0d1c"
CARTAO = "#171a30"
CARTAO2 = "#1e2242"
CAMPO_BG = "#101328"
TEXTO = "#f2f2ff"
MUTED = "#a3a7cf"
ROXO = "#8b7bff"
ROXO_CLARO = "#b9afff"
VERDE = "#43e08a"
VERMELHO = "#ff6473"
AMARELO = "#ffb84d"
BORDA = "#2c3060"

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
jogo_selecionado = ""        # título real da janela (modo janela aberta)
jogo_arquivo = ""            # caminho do atalho/exe escolhido na pasta
jogo_nome = ""               # nome bonito do jogo escolhido
controle_usuario = False
pausado_desde = None
restante_pausado = None
_save_job = None
_ultimo_snapshot = None
estimativa_min = None
inicio_real = None
EXTENSOES_JOGO = {".lnk", ".exe", ".bat", ".cmd", ".url"}
LINK_VIDEO_TUTORIAL = ""  # TODO Guilherme: colar aqui o link do vídeo tutorial quando gravar
terminar_se_faltar_pouco = None  # BooleanVar criado na UI
_graca_usada = False

def acordado(ligar):
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if ligar else 0x80000000)
    except Exception:
        pass

def termos():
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

def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto).lower())
                   if not unicodedata.combining(c))

def nome_limpo(titulo):
    limpo = re.sub(r"(https?://|www\.)\S+", "", titulo).strip(" -|")
    return limpo[:60] or "Janela sem nome"

# ---------- pasta de jogos ----------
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
    canvas.create_oval(2, 2, 30, 30, fill=cor, outline="")
    canvas.create_text(16, 16, text=(normalizar(texto).strip()[:1] or "?").upper(),
                       fill="#0b0d1c", font=("Segoe UI", 12, "bold"))

def selecionar_arquivo(jogo):
    global jogo_arquivo, jogo_nome, jogo_selecionado
    jogo_arquivo, jogo_nome, jogo_selecionado = jogo["caminho"], jogo["nome"], ""
    rotulo_jogo_escolhido.config(text=f"🎮 Jogo escolhido: {jogo_nome}", fg=VERDE)
    status.set(f"Jogo escolhido: {jogo_nome}. Escreva a tarefa e clique em Agendar.")
    mostrar_jogos_pasta()
    agendar_autosave()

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
                             "atalhos dos jogos, e escolha a pasta aqui em cima.",
                 bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 9),
                 wraplength=520, justify="left").pack(anchor="w", pady=4)
        return
    pasta = resolver_pasta(texto)
    if pasta is None:
        tk.Label(caixa, text="⚠ Pasta não encontrada. Confira o nome ou clique em "
                             "“Escolher pasta” pra apontar direto.",
                 bg=caixa["bg"], fg=AMARELO, font=("Segoe UI", 9),
                 wraplength=520, justify="left").pack(anchor="w", pady=4)
        return
    jogos = listar_jogos_pasta(pasta)
    if not jogos:
        tk.Label(caixa, text=f"Pasta “{pasta.name}” achada, mas está vazia de jogos. "
                             "Coloque atalhos (.lnk) ou executáveis (.exe) dentro dela.",
                 bg=caixa["bg"], fg=AMARELO, font=("Segoe UI", 9),
                 wraplength=520, justify="left").pack(anchor="w", pady=4)
        return
    tk.Label(caixa, text=f"Pasta “{pasta.name}” — {len(jogos)} jogo(s). Clique pra escolher:",
             bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(2, 4))
    for jogo in jogos[:12]:
        escolhido = jogo["caminho"] == jogo_arquivo
        fundo = CARTAO2 if escolhido else caixa["bg"]
        linha_r = tk.Frame(caixa, bg=fundo, cursor="hand2",
                           highlightbackground=VERDE if escolhido else BORDA,
                           highlightthickness=1 if escolhido else 0)
        linha_r.pack(fill="x", pady=2)
        icone = tk.Canvas(linha_r, width=32, height=32, bg=fundo, highlightthickness=0)
        icone.pack(side="left", padx=6, pady=3)
        desenhar_icone(icone, jogo["nome"], fundo)
        rot = tk.Label(linha_r, text=jogo["nome"], bg=fundo, fg=TEXTO,
                       font=("Segoe UI", 11, "bold" if escolhido else "normal"), anchor="w")
        rot.pack(side="left", fill="x", expand=True)
        tipo = tk.Label(linha_r, text=("✔ escolhido" if escolhido else jogo["tipo"]),
                        bg=fundo, fg=VERDE if escolhido else MUTED, font=("Segoe UI", 9, "bold"))
        tipo.pack(side="right", padx=10)
        for w in (linha_r, icone, rot, tipo):
            w.bind("<Button-1>", lambda e, j=jogo: selecionar_arquivo(j))
    if len(jogos) > 12:
        tk.Label(caixa, text=f"… e mais {len(jogos) - 12} na pasta.",
                 bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")

def escolher_pasta():
    inicial = resolver_pasta(pasta_entry.get()) or Path.home()
    escolhida = filedialog.askdirectory(title="Escolha a pasta com os jogos",
                                        initialdir=str(inicial))
    if escolhida:
        pasta_entry.delete(0, "end")
        pasta_entry.insert(0, escolhida)
        mostrar_jogos_pasta()
        agendar_autosave()

def abrir_jogo_escolhido():
    if not jogo_arquivo:
        return status.set("Escolha um jogo da pasta primeiro.")
    try:
        os.startfile(jogo_arquivo)
        status.set(f"Abrindo {jogo_nome}… espere ele carregar.")
        return True
    except OSError as e:
        status.set(f"Não consegui abrir {jogo_nome}: {e}")
        return False

# ---------- janela aberta (alternativa) ----------
def coletar_janelas():
    nomes.clear()
    try:
        titulos = gw.getAllTitles()
    except Exception:
        titulos = []
    for titulo in titulos:
        if titulo.strip() and titulo not in ("Vigília", "Program Manager"):
            n = nome_limpo(titulo)
            base, k = n, 2
            while n in nomes:
                n = f"{base} ({k})"; k += 1
            nomes[n] = titulo
    return nomes

def pontuar(busca, candidato):
    b, c = normalizar(busca).strip(), normalizar(candidato)
    if not b:
        return 0
    if b == c:
        return 100
    if c.startswith(b):
        return 80
    if b in c:
        return 60
    pedacos = b.split()
    if all(p in c for p in pedacos):
        return 40
    return -1

def selecionar_janela(nome_exibido):
    global jogo_selecionado, jogo_arquivo, jogo_nome
    jogo_selecionado = nomes.get(nome_exibido, "")
    jogo_arquivo, jogo_nome = "", nome_exibido
    rotulo_jogo_escolhido.config(text=f"🎮 Jogo escolhido: {nome_exibido} (janela aberta)",
                                 fg=VERDE)
    status.set(f"Jogo escolhido: {nome_exibido}")
    mostrar_janelas()
    agendar_autosave()

def mostrar_janelas(*_):
    try:
        caixa = caixa_janelas
    except NameError:
        return
    for w in caixa.winfo_children():
        w.destroy()
    coletar_janelas()
    busca = janela_entry.get()
    achados = sorted((n for n in nomes if pontuar(busca, n) >= 0),
                     key=lambda n: (-pontuar(busca, n), n.lower()))[:6]
    if not achados:
        tk.Label(caixa, text="Nenhuma janela aberta achada.",
                 bg=caixa["bg"], fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        return
    for n in achados:
        escolhido = nomes.get(n) == jogo_selecionado and jogo_selecionado
        fundo = CARTAO2 if escolhido else caixa["bg"]
        linha_r = tk.Frame(caixa, bg=fundo, cursor="hand2")
        linha_r.pack(fill="x", pady=1)
        icone = tk.Canvas(linha_r, width=32, height=32, bg=fundo, highlightthickness=0)
        icone.pack(side="left", padx=6, pady=2)
        desenhar_icone(icone, n, fundo)
        rot = tk.Label(linha_r, text=n, bg=fundo, fg=TEXTO, font=("Segoe UI", 10), anchor="w")
        rot.pack(side="left", fill="x", expand=True)
        for w in (linha_r, icone, rot):
            w.bind("<Button-1>", lambda e, n=n: selecionar_janela(n))

def alternar_janelas():
    if caixa_janelas_wrap.winfo_ismapped():
        caixa_janelas_wrap.pack_forget()
        btn_janelas.config(text="▸ Ou escolher uma janela já aberta")
    else:
        caixa_janelas_wrap.pack(fill="x", pady=(4, 0))
        btn_janelas.config(text="▾ Janela já aberta (clique pra fechar)")
        mostrar_janelas()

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
                return True, arq
            if comando:
                return False, arq  # gravado, mas o exe mudou de lugar
        except (OSError, ValueError):
            continue
    return False, None

def verificar_conexao():
    """Retorna (estado, titulo, detalhe). estado: ok | aviso | erro."""
    escolha = ia.get() if "ia" in globals() else "Lembrete (grátis)"
    desktop_ok, arq = claude_desktop_conectado()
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
    if escolha == "Lembrete (grátis)":
        return "aviso", "IA não conectada (modo Lembrete)", \
            detalhe + "\nO Lembrete só copia o pedido — nenhuma IA joga sozinha."
    if escolha == "Muse Code":
        if muse_exe:
            return "ok", "IA conectada: Muse Code", detalhe
        return "erro", "IA não conectada: Muse Code não encontrado", detalhe
    if claude_exe:
        return "ok", "IA conectada: Claude Code", detalhe
    return "erro", "IA não conectada: Claude Code não encontrado", detalhe

def atualizar_status_conexao(*_):
    try:
        estado, titulo, detalhe = verificar_conexao()
        cor = {"ok": VERDE, "aviso": AMARELO, "erro": VERMELHO}[estado]
        ponto_conexao.delete("all")
        ponto_conexao.create_oval(3, 3, 21, 21, fill=cor, outline="")
        rotulo_conexao.config(text=titulo, fg=cor)
        detalhe_conexao.config(text=detalhe)
    except (NameError, tk.TclError):
        pass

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

TUTORIAIS = {
    "Claude": "1. Clique em Ligar no Claude Desktop.\n2. Saia do Claude pela bandeja e abra de novo.\n3. Em uma conversa nova, peça: use a Vigília e olhe a tela do meu jogo.\n\nSe falhar, veja em %APPDATA%\\Claude\\logs o arquivo mcp-server-vigilia.log.",
    "Muse": "Use o Muse Code (o chat do site não alcança o seu PC).\n1. Copiar configuração.\n2. Cadastre como conector MCP local.\n3. muse login.",
    "ChatGPT": "O site do ChatGPT não se liga a um conector local como este. Uma extensão de navegador está nos planos, ainda não existe.",
    "Gemini": "O site do Gemini não se liga a este conector. Programas que aceitam MCP local podem usar Copiar configuração (não testado).",
    "Pasta de jogos": "1. Crie uma pasta com o nome que quiser (ex.: Meus Jogos).\n2. Coloque dentro os atalhos dos jogos que a IA vai upar pra você.\n3. No app, clique em Escolher pasta e aponte pra ela.\n4. Clique no jogo da lista, escreva a tarefa e agende.\n\nNa hora marcada, a Vigília abre o jogo e a IA assume.",
}

def ajuda():
    painel = tk.Frame(app, bg=FUNDO)
    painel.place(relx=0, rely=1, relwidth=1, relheight=1)
    miolo = tk.Frame(painel, bg=FUNDO)
    miolo.pack(expand=True)
    tk.Label(miolo, text="Como conectar", bg=FUNDO, fg=TEXTO,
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
    mostrar("Pasta de jogos")
    deslizar(1, 0)

# ---------- autosave, histórico e favoritos ----------
def _ler_prefs():
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def _gravar_prefs(dados):
    try:
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, PREFS)
    except OSError:
        pass

def snapshot_campos():
    try:
        return {"pasta": pasta_entry.get(), "jogo_arquivo": jogo_arquivo,
                "jogo_nome": jogo_nome, "jogo": jogo_nome,
                "tarefa": tarefa.get("1.0", "end").strip(),
                "hora": hora.get(), "minutos": minutos.get(), "ia": ia.get()}
    except (NameError, tk.TclError):
        return None

def salvar_autosave(incompleta=True):
    global _ultimo_snapshot
    snap = snapshot_campos()
    if snap is None:
        return
    dados = _ler_prefs()
    dados.update(snap)
    dados["incompleta"] = incompleta
    dados["salvo_em"] = dt.datetime.now().isoformat(timespec="seconds")
    _gravar_prefs(dados)
    _ultimo_snapshot = snap

def agendar_autosave(*_):
    global _save_job
    try:
        if _save_job:
            app.after_cancel(_save_job)
        _save_job = app.after(600, salvar_autosave)
    except (NameError, tk.TclError):
        pass

def registrar_historico():
    snap = snapshot_campos()
    if not snap or not snap["tarefa"]:
        return
    dados = _ler_prefs()
    hist = [h for h in dados.get("historico", []) if h.get("tarefa") != snap["tarefa"]]
    hist.insert(0, {**snap, "quando": dt.datetime.now().strftime("%d/%m %H:%M")})
    dados["historico"] = hist[:8]
    _gravar_prefs(dados)
    mostrar_historico()

def aplicar_registro(reg):
    global jogo_arquivo, jogo_nome, jogo_selecionado
    if reg.get("pasta"):
        pasta_entry.delete(0, "end"); pasta_entry.insert(0, reg["pasta"])
    jogo_arquivo = reg.get("jogo_arquivo", "")
    jogo_nome = reg.get("jogo_nome") or reg.get("jogo", "")
    jogo_selecionado = ""
    if jogo_nome:
        rotulo_jogo_escolhido.config(text=f"🎮 Jogo escolhido: {jogo_nome}", fg=VERDE)
    mostrar_jogos_pasta()
    modelo(reg.get("tarefa", ""))
    if reg.get("hora"):
        por(hora, reg["hora"])
    if reg.get("minutos"):
        por(minutos, reg["minutos"])
    if reg.get("ia") in ia["values"]:
        ia.set(reg["ia"])
        atualizar_status_conexao()
    status.set("Tarefa reaplicada. Confira e clique em Agendar.")
    agendar_autosave()

def mostrar_historico():
    try:
        caixa = caixa_historico
    except NameError:
        return
    for w in caixa.winfo_children():
        w.destroy()
    dados = _ler_prefs()
    itens = [("★ ", f) for f in dados.get("favoritos", [])] + \
            [("", h) for h in dados.get("historico", [])]
    if not itens:
        tk.Label(caixa, text="Nenhuma tarefa ainda.", bg=caixa["bg"], fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w")
        return
    for prefixo, reg in itens[:8]:
        texto = f"{prefixo}{reg.get('jogo_nome') or reg.get('jogo', '')} — {reg.get('tarefa', '')}"[:66]
        b = tk.Button(caixa, text=texto, anchor="w", relief="flat", cursor="hand2",
                      bg=caixa["bg"], fg=TEXTO, font=("Segoe UI", 9),
                      command=lambda r=reg: aplicar_registro(r))
        b.pack(fill="x", pady=1)
        b.bind("<Enter>", lambda e, b=b: b.config(bg=CARTAO2))
        b.bind("<Leave>", lambda e, b=b: b.config(bg=caixa["bg"]))

def favoritar():
    snap = snapshot_campos()
    if not snap or not snap["tarefa"]:
        return status.set("Escreva a tarefa antes de favoritar.")
    dados = _ler_prefs()
    favs = [f for f in dados.get("favoritos", []) if f.get("tarefa") != snap["tarefa"]]
    favs.insert(0, snap)
    dados["favoritos"] = favs[:5]
    _gravar_prefs(dados)
    mostrar_historico()
    status.set("★ Favorito salvo — fica no topo da lista, 1 clique pra reaplicar.")

def limpar_tarefa():
    global jogo_arquivo, jogo_nome, jogo_selecionado
    modelo("")
    jogo_arquivo = jogo_nome = jogo_selecionado = ""
    rotulo_jogo_escolhido.config(text="Nenhum jogo escolhido ainda", fg=MUTED)
    mostrar_jogos_pasta()
    status.set("Campos limpos.")
    agendar_autosave()

# ---------- assumir / devolver o controle ----------
def _pids_filhos(pid):
    class PROCESSENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong),
                    ("th32ProcessID", ctypes.c_ulong),
                    ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                    ("th32ModuleID", ctypes.c_ulong), ("cntThreads", ctypes.c_ulong),
                    ("th32ParentProcessID", ctypes.c_ulong),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_ulong),
                    ("szExeFile", ctypes.c_char * 260)]
    filhos = []
    try:
        snap = ctypes.windll.kernel32.CreateToolhelp32Snapshot(0x2, 0)
        entrada = PROCESSENTRY32(); entrada.dwSize = ctypes.sizeof(entrada)
        ok = ctypes.windll.kernel32.Process32First(snap, ctypes.byref(entrada))
        while ok:
            if entrada.th32ParentProcessID == pid:
                filhos.append(entrada.th32ProcessID)
            ok = ctypes.windll.kernel32.Process32Next(snap, ctypes.byref(entrada))
        ctypes.windll.kernel32.CloseHandle(snap)
    except Exception:
        pass
    return filhos

def _suspender_arvore(pid, retomar=False):
    feitos = 0
    for alvo in [pid] + _pids_filhos(pid):
        try:
            handle = ctypes.windll.kernel32.OpenProcess(0x0800, False, alvo)
            if handle:
                funcao = (ctypes.windll.ntdll.NtResumeProcess if retomar
                          else ctypes.windll.ntdll.NtSuspendProcess)
                if funcao(handle) == 0:
                    feitos += 1
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass
    return feitos

def atualizar_botoes_controle():
    try:
        btn_assumir.config(state="disabled" if controle_usuario else "normal")
        btn_devolver.config(state="normal" if controle_usuario else "disabled")
        rotulo_controle.config(
            text="✋ Você está no controle — IA pausada" if controle_usuario
                 else "🤖 IA no controle" if proc else "Pronta — ninguém jogando ainda",
            fg=AMARELO if controle_usuario else VERDE if proc else MUTED)
    except (NameError, tk.TclError):
        pass

def assumir_controle():
    global controle_usuario, pausado_desde, restante_pausado
    if controle_usuario:
        return
    controle_usuario = True
    pausado_desde = dt.datetime.now()
    if proc and proc.poll() is None:
        _suspender_arvore(proc.pid)
        status.set("✋ Você assumiu o controle. IA pausada — mouse e teclado são seus.")
    elif inicio:
        restante_pausado = max(inicio - pausado_desde, dt.timedelta(0))
        status.set("✋ Você assumiu o controle. A tarefa agendada está pausada.")
    else:
        status.set("✋ Você está no controle. Nenhuma tarefa rodando agora.")
    atualizar_botoes_controle()

def devolver_controle():
    global controle_usuario, pausado_desde, restante_pausado, inicio, fim
    if not controle_usuario:
        return
    pausa = dt.datetime.now() - pausado_desde if pausado_desde else dt.timedelta(0)
    controle_usuario = False
    pausado_desde = None
    if proc and proc.poll() is None:
        _suspender_arvore(proc.pid, retomar=True)
        if fim:
            fim += pausa
        status.set(f"🤖 Controle devolvido pra IA. Para no máximo {fim:%H:%M}.")
    elif inicio and restante_pausado is not None:
        inicio = dt.datetime.now() + restante_pausado
        if fim:
            fim += pausa
        restante_pausado = None
        status.set(f"🤖 Controle devolvido. Começa {inicio:%d/%m %H:%M}.")
    else:
        status.set("🤖 Controle devolvido. Pronta pra agendar.")
    atualizar_botoes_controle()

def parse_duracao(texto):
    t = normalizar(str(texto)).replace(" ", "")
    m = re.fullmatch(r"(\d+):(\d{1,2})", t)
    if m:
        total = int(m.group(1)) * 60 + int(m.group(2))
        return dt.timedelta(minutes=total) if total > 0 else None
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)(?:min|m)?)?", t)
    if m and (m.group(1) or m.group(2)):
        total = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
        if total > 0:
            return dt.timedelta(minutes=total)
    return None

def estimar_minutos(texto_tarefa, limite_min):
    palavras = len(texto_tarefa.split())
    base = 5 + palavras * 0.6
    if any(k in normalizar(texto_tarefa) for k in
           ("missao", "farm", "grind", "nivel", "level", "complet", "todos", "todas", "upar")):
        base *= 1.8
    return max(2, min(round(base), int(limite_min)))

def texto_estimativa():
    agora = dt.datetime.now()
    if controle_usuario:
        return "⏸ Pausado por você"
    if proc and estimativa_min and inicio_real:
        decorrido = (agora - inicio_real).total_seconds() / 60
        resta_est = max(estimativa_min - decorrido, 1)
        if fim:
            resta_est = min(resta_est, max((fim - agora).total_seconds() / 60, 0))
        return f"⏱ Estimativa: ~{round(resta_est)} min pra terminar"
    if estimativa_min:
        return f"⏱ Estimativa: ~{estimativa_min} min de tarefa"
    return "⏱ Estimativa: aparece ao agendar"

def montar_pedido(alvo, texto):
    """Prompt escondido: a IA vê isto sempre que a tarefa começa."""
    video = (f"\nVídeo tutorial da Vigília: {LINK_VIDEO_TUTORIAL}"
             if LINK_VIDEO_TUTORIAL else
             "\n(Vídeo tutorial ainda não publicado.)")
    graca = ("Se o tempo acabar faltando pouco pra terminar a missão atual, "
             "termine aquela missão e só então pare."
             if terminar_se_faltar_pouco is not None and terminar_se_faltar_pouco.get()
             else "Quando o tempo acabar, pare na hora, mesmo no meio da missão.")
    return (
        "Use o conector vigilia. " + alvo + video + "\n"
        "REGRAS — aja como humano: clique na pasta, selecione o jogo, entre nele e "
        "ande normalmente (inclusive girar 360 nos jogos que permitem). Nada de "
        "teleporte de mouse nem movimentos secos: o conector já move o mouse em "
        "curva suave com cursor roxo visível; espere entre ações como uma pessoa.\n"
        "Veja o inventário e pegue antes os itens essenciais. Se travar, procure "
        "outra saída; se não der, pare e explique. Não compre nem troque nada. "
        "Não use cheat, exploit nem tente virar admin/moderador: se pedirem algo "
        "impossível assim, explique por que não dá e ofereça o que você pode fazer "
        "(farm, missões, ajudar em outra coisa).\n"
        + graca + "\n"
        f"Tarefa do jogador: {texto}. Ao terminar, use parar e relate o que fez "
        "e o que não conseguiu fazer.")

def relatorio_final():
    """Relato honesto ao acabar o tempo: o que o registro mostra."""
    try:
        linhas = (DADOS / "vigilia.log").read_text(encoding="utf-8", errors="ignore").strip().splitlines()
        resumo = linhas[-1][:220] if linhas else "sem registro da IA"
    except OSError:
        resumo = "sem registro da IA"
    texto = (f"⏰ Tempo encerrado em {jogo_nome or 'jogo'}. "
             f"Último registro: {resumo}. Confira no jogo o que foi feito.")
    status.set(texto)
    chat_adicionar("Vigília", texto)

def agendar():
    global inicio, fim, pedido, ia_atual, estimativa_min
    if inicio or proc:
        return status.set("Já existe uma tarefa. Pare antes.")
    texto = tarefa.get("1.0", "end").strip()
    if not jogo_nome:
        return status.set("Escolha o jogo na lista da pasta primeiro.")
    if not texto:
        return status.set("Escreva a tarefa.")
    if jogo_arquivo and not Path(jogo_arquivo).exists():
        return status.set("⚠ O atalho do jogo sumiu da pasta. Escolha de novo.")
    try:
        agora = quando = dt.datetime.now()
        duracao = parse_duracao(minutos.get())
        if duracao is None:
            raise ValueError
        if hora.get().strip().lower() != "agora":
            h = dt.datetime.strptime(hora.get().strip(), "%H:%M")
            quando = agora.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0)
            if quando < agora:
                quando += dt.timedelta(days=1)
    except ValueError:
        return status.set("Horário: agora ou HH:MM. Tempo livre: ex. 90, 45min, 1h30, 2h.")
    salvar_autosave(incompleta=False)
    registrar_historico()
    inicio, fim, ia_atual = quando, quando + duracao, ia.get()
    estimativa_min = estimar_minutos(texto, duracao.total_seconds() / 60)
    if jogo_selecionado:
        alvo = f"Escolha a janela com título: {jogo_selecionado}."
    else:
        alvo = (f"O jogo {jogo_nome} foi aberto agora pela Vigília. Liste as janelas, "
                f"espere ele carregar e escolha a janela do jogo {jogo_nome}.")
    pedido = montar_pedido(alvo, texto)
    acordado(True)
    estado, titulo, _ = verificar_conexao()
    aviso = "" if estado == "ok" else f" ⚠ {titulo}."
    status.set(f"✔ Agendado: {jogo_nome}, começa {inicio:%d/%m %H:%M}, "
               f"para no máximo {fim:%H:%M}. Estimativa: ~{estimativa_min} min.{aviso}")

def parar(motivo="Parado.", concluir=False):
    global proc, inicio, controle_usuario, pausado_desde, restante_pausado, inicio_real
    if proc and proc.poll() is None:
        if controle_usuario:
            _suspender_arvore(proc.pid, retomar=True)
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            pass
    proc = inicio = inicio_real = None
    controle_usuario = False
    pausado_desde = restante_pausado = None
    acordado(False)
    if concluir:
        salvar_autosave(incompleta=False)
        try:
            app.bell()
        except (NameError, tk.TclError):
            pass
    status.set(motivo)
    atualizar_botoes_controle()
    atualizar_progresso()

def iniciar_agora():
    por(hora, "agora")
    agendar()

def iniciar():
    global proc, inicio, inicio_real, _graca_usada
    _graca_usada = False
    inicio_real = dt.datetime.now()
    try:
        if hotbar is None:
            criar_hotbar()
        else:
            hotbar.deiconify()
    except Exception:
        pass
    if jogo_arquivo:
        abrir_jogo_escolhido()
    if ia_atual == "Lembrete (grátis)":
        app.clipboard_clear()
        app.clipboard_append(pedido)
        app.deiconify()
        app.bell()
        inicio = None
        acordado(False)
        status.set("Hora! Jogo aberto e pedido copiado: cole no seu chat (Ctrl+V).")
        return messagebox.showinfo("Vigília", status.get())
    exe = shutil.which("muse" if ia_atual == "Muse Code" else "claude")
    if not exe:
        return parar(f"✘ {ia_atual} não encontrado neste PC — IA não conectada.")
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
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    status.set(f"🤖 IA no controle em {jogo_nome}. Para no máximo {fim:%H:%M}.")
    atualizar_botoes_controle()
    atualizar_status_conexao()

def atualizar_progresso():
    try:
        agora = dt.datetime.now()
        if controle_usuario:
            texto_prog.set("✋ Pausado — você está no controle")
        elif proc and fim:
            resta = max(fim - agora, dt.timedelta(0))
            total = max((fim - inicio).total_seconds(), 1) if inicio else 1
            barra_prog["value"] = 100 * (1 - resta.total_seconds() / total)
            texto_prog.set(f"⏳ Faltam {str(resta).split('.')[0]} (para às {fim:%H:%M})")
        elif inicio:
            resta = max(inicio - agora, dt.timedelta(0))
            barra_prog["value"] = 0
            texto_prog.set(f"🕐 Começa em {str(resta).split('.')[0]}")
        else:
            barra_prog["value"] = 0
            texto_prog.set("")
        rotulo_estimativa.config(text=texto_estimativa())
    except (NameError, tk.TclError):
        pass
    atualizar_hotbar()

def relogio():
    global _ultimo_snapshot, _graca_usada, fim
    agora = dt.datetime.now()
    snap = snapshot_campos()
    if snap is not None and snap != _ultimo_snapshot:
        agendar_autosave()
    if not controle_usuario:
        if inicio and not proc and agora >= inicio:
            iniciar()
        elif proc and proc.poll() is not None:
            parar("✔ A IA encerrou. Confira o jogo." if proc.returncode == 0
                  else "Erro. Veja vigilia.log.", concluir=True)
        elif proc and fim and agora >= fim:
            if (terminar_se_faltar_pouco is not None and terminar_se_faltar_pouco.get()
                    and not _graca_usada):
                _graca_usada = True
                fim += dt.timedelta(minutes=10)
                status.set("⏳ Tempo acabou, mas falta pouco: +10 min pra terminar a missão e sair.")
                chat_adicionar("Vigília", "Tempo acabou faltando pouco — dei +10 min pra terminar a missão.")
            else:
                relatorio_final()
                parar(status.get(), concluir=True)
    atualizar_progresso()
    app.after(1000, relogio)

# ---------- barrinha flutuante estilo Game Bar (só a parte de cima) ----------
hotbar = None
hotbar_extra = None
hotbar_rotulos = {}

def _botao_redondo(pai, simbolo, acao, cor="#262a45"):
    c = tk.Canvas(pai, width=44, height=44, bg="#14162a", highlightthickness=0, cursor="hand2")
    circulo = c.create_oval(2, 2, 42, 42, fill=cor, outline="#3a3f75", width=2)
    c.create_text(22, 22, text=simbolo, fill=TEXTO, font=("Segoe UI", 15, "bold"))
    c.bind("<Button-1>", lambda e: acao())
    c.bind("<Enter>", lambda e: c.itemconfig(circulo, fill=ROXO))
    c.bind("<Leave>", lambda e: c.itemconfig(circulo, fill=cor))
    c.pack(side="left", padx=3, pady=5)
    return c

def criar_hotbar():
    global hotbar, hotbar_extra
    hotbar = tk.Toplevel(app)
    hotbar.overrideredirect(True)
    hotbar.attributes("-topmost", True)
    try:
        hotbar.attributes("-alpha", 0.94)
    except tk.TclError:
        pass
    hotbar.configure(bg="#14162a")
    largura = 620
    x = max((hotbar.winfo_screenwidth() - largura) // 2, 0)
    hotbar.geometry(f"{largura}x56+{x}+10")
    barra = tk.Frame(hotbar, bg="#14162a")
    barra.pack(fill="x")
    mini = tk.Canvas(barra, width=34, height=38, bg="#14162a", highlightthickness=0)
    mini.pack(side="left", padx=(10, 2), pady=5)
    mini.create_polygon(17, 3, 25, 10, 26, 20, 20, 30, 15, 32, 9, 24, 9, 13,
                        smooth=True, fill=ROXO, outline="")
    mini.create_line(17, 5, 18, 20, 14, 36, fill="#efeaff", width=2, smooth=True)
    hotbar_rotulos["relogio"] = tk.Label(barra, text="--:--", bg="#14162a", fg=TEXTO,
                                         font=("Segoe UI", 13, "bold"))
    hotbar_rotulos["relogio"].pack(side="left", padx=6)
    hotbar_rotulos["estimativa"] = tk.Label(barra, text="", bg="#14162a", fg="#cfc6ff",
                                            font=("Segoe UI", 10, "bold"))
    hotbar_rotulos["estimativa"].pack(side="left", padx=4)
    _botao_redondo(barra, "✋", assumir_controle, "#4a3a1a")
    _botao_redondo(barra, "↩", devolver_controle, "#1d4030")
    _botao_redondo(barra, "⏹", lambda: parar("Parado pela barrinha."), "#4a2230")
    _botao_redondo(barra, "ⓘ", alternar_extra_hotbar)
    _botao_redondo(barra, "▾", lambda: app.deiconify() or app.lift())
    arrasto = {}
    def pegar(e):
        arrasto["x"], arrasto["y"] = e.x_root - hotbar.winfo_x(), e.y_root - hotbar.winfo_y()
    def mover(e):
        hotbar.geometry(f"+{e.x_root - arrasto['x']}+{e.y_root - arrasto['y']}")
    for w in (barra, hotbar_rotulos["relogio"], hotbar_rotulos["estimativa"]):
        w.bind("<Button-1>", pegar)
        w.bind("<B1-Motion>", mover)
    hotbar_extra = tk.Frame(hotbar, bg="#14162a", padx=14, pady=8)
    hotbar_rotulos["extra"] = tk.Label(hotbar_extra, text="", bg="#14162a", fg=TEXTO,
                                       font=("Segoe UI", 10), justify="left", anchor="w",
                                       wraplength=540)
    hotbar_rotulos["extra"].pack(fill="x")
    linha_extra = tk.Frame(hotbar_extra, bg="#14162a")
    linha_extra.pack(fill="x", pady=(6, 2))
    for texto_b, acao in (("⏹ Parar tarefa", lambda: parar("Parado pelo painel.")),
                          ("✋ Assumir", assumir_controle),
                          ("↩ Devolver", devolver_controle),
                          ("Abrir janela", lambda: app.deiconify() or app.lift())):
        tk.Button(linha_extra, text=texto_b, command=acao, relief="flat", cursor="hand2",
                  bg="#262a45", fg=TEXTO, font=("Segoe UI", 9, "bold"),
                  padx=10, pady=4).pack(side="left", padx=3)
    atualizar_hotbar()

def alternar_extra_hotbar():
    if hotbar_extra is None:
        return
    if hotbar_extra.winfo_ismapped():
        hotbar_extra.pack_forget()
        hotbar.geometry(f"{hotbar.winfo_width()}x56")
    else:
        hotbar_extra.pack(fill="x")
        hotbar.geometry(f"{hotbar.winfo_width()}x200")
    atualizar_hotbar()

def alternar_hotbar():
    if hotbar is None:
        criar_hotbar()
    elif hotbar.winfo_ismapped():
        hotbar.withdraw()
    else:
        hotbar.deiconify()
        hotbar.attributes("-topmost", True)

def atualizar_hotbar():
    if hotbar is None or not hotbar.winfo_exists():
        return
    try:
        hotbar_rotulos["relogio"].config(text=dt.datetime.now().strftime("%H:%M"))
        hotbar_rotulos["estimativa"].config(text=texto_estimativa())
        estado = ("✋ Você no controle" if controle_usuario else
                  "🤖 IA no controle" if proc else
                  "🕐 Agendada" if inicio else "Pronta")
        agora = dt.datetime.now()
        decorrido = (str(agora - inicio_real).split(".")[0]
                     if proc and inicio_real else "—")
        restante = (str(max(fim - agora, dt.timedelta(0))).split(".")[0]
                    if fim and (proc or inicio) else "—")
        _, titulo_conexao, _ = verificar_conexao()
        hotbar_rotulos["extra"].config(text=(
            f"{estado}  •  {texto_estimativa()}  •  {titulo_conexao}\n"
            f"🎮 Jogo: {jogo_nome or '—'}\n"
            f"📝 Tarefa: {tarefa.get('1.0', 'end').strip()[:90] or '—'}\n"
            f"⏳ Decorrido: {decorrido}  •  Restante (limite): {restante}  •  IA: {ia.get()}\n"
            f"{status.get()}"))
        hotbar.attributes("-topmost", True)
    except (NameError, tk.TclError):
        pass

# ---------- chat com a IA ----------
def chat_adicionar(quem, texto):
    try:
        chat_caixa.config(state="normal")
        chat_caixa.insert("end", f"{quem}: {texto}\n\n")
        chat_caixa.see("end")
        chat_caixa.config(state="disabled")
    except (NameError, tk.TclError):
        pass

def _resposta_local(mensagem):
    m = normalizar(mensagem)
    if any(k in m for k in ("adm", "admin", "moderador", "cheat", "hack", "robux gratis", "item gratis")):
        return ("Isso eu não consigo fazer: virar adm/moderador ou usar cheat depende "
                "dos donos do jogo e pode banir sua conta. O que eu posso fazer por "
                "você: farmar, completar missões, upar seu personagem e ajudar a "
                "juntar itens jogando normalmente. Quer que eu faça alguma dessas?")
    return ("Pra eu responder e jogar de verdade, conecte uma IA (Muse Code ou "
            "Claude Code) no cartão Conexão — ela roda em segundo plano e responde "
            "aqui no chat. Enquanto isso, você pode escolher o jogo na pasta, "
            "escrever a tarefa e clicar em INICIAR.")

def chat_enviar(*_):
    mensagem = chat_entry.get().strip()
    if not mensagem:
        return
    chat_entry.delete(0, "end")
    chat_adicionar("Você", mensagem)
    escolha = ia.get()
    exe = shutil.which("muse" if escolha == "Muse Code" else "claude") \
        if escolha != "Lembrete (grátis)" else None
    if not exe:
        chat_adicionar("Vigília", _resposta_local(mensagem))
        return
    chat_adicionar("Vigília", "Pensando… (a IA roda em segundo plano)")
    contexto = montar_pedido(
        f"O jogador está conversando pelo chat da Vigília. Jogo escolhido: {jogo_nome or 'nenhum ainda'}.",
        mensagem)
    def rodar():
        try:
            if escolha == "Muse Code":
                comando = [exe, "exec", contexto]
            else:
                arq = DADOS / "mcp.json"
                arq.write_text(json.dumps(CONFIG), encoding="utf-8")
                comando = [exe, "-p", contexto, "--mcp-config", str(arq),
                           "--allowedTools", "mcp__vigilia"]
            r = subprocess.run(comando, capture_output=True, text=True, timeout=600,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            resposta = (r.stdout or r.stderr or "A IA não respondeu.").strip()[-3000:]
        except Exception as e:
            resposta = f"Não consegui falar com a IA: {e}"
        try:
            app.after(0, chat_adicionar, "Vigília", resposta)
        except Exception:
            pass
    import threading
    threading.Thread(target=rodar, daemon=True).start()

# ---------- janela principal ----------
if not termos():
    sys.exit()
app = tk.Tk()
app.title("Vigília")
app.configure(bg=FUNDO)
app.minsize(980, 640)
try:
    app.attributes("-alpha", 0.0)
except tk.TclError:
    pass
estilo = ttk.Style()
estilo.theme_use("clam")
estilo.configure("TCombobox", fieldbackground=CAMPO_BG, foreground=TEXTO,
                 background=CARTAO2, arrowcolor=TEXTO, bordercolor=BORDA,
                 lightcolor=BORDA, darkcolor=BORDA, padding=6)
estilo.map("TCombobox", fieldbackground=[("readonly", CAMPO_BG)],
           foreground=[("readonly", TEXTO)])
estilo.configure("Vigilia.Horizontal.TProgressbar", troughcolor=CAMPO_BG,
                 background=ROXO, bordercolor=CAMPO_BG, lightcolor=ROXO, darkcolor=ROXO)
CAMPO = dict(bg=CAMPO_BG, fg=TEXTO, insertbackground=TEXTO, relief="flat",
             font=("Segoe UI", 11), highlightbackground=BORDA,
             highlightcolor=ROXO, highlightthickness=1)

def cartao(pai, titulo, subtitulo=""):
    q = tk.Frame(pai, bg=CARTAO, padx=22, pady=16,
                 highlightbackground=BORDA, highlightthickness=1)
    q.pack(fill="x", pady=(0, 14))
    tk.Label(q, text=titulo, bg=CARTAO, fg=TEXTO,
             font=("Segoe UI", 13, "bold")).pack(anchor="w")
    if subtitulo:
        tk.Label(q, text=subtitulo, bg=CARTAO, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=560, justify="left").pack(anchor="w", pady=(2, 8))
    else:
        tk.Frame(q, bg=CARTAO, height=8).pack()
    return q

def rotulo(pai, texto):
    tk.Label(pai, text=texto, bg=pai["bg"], fg=TEXTO,
             font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 3))

def botao(pai, texto, acao, cor=CARTAO2, letra=TEXTO, fonte=10):
    b = tk.Button(pai, text=texto, command=acao, bg=cor, fg=letra, relief="flat",
                  cursor="hand2", font=("Segoe UI", fonte, "bold"), pady=7, padx=10,
                  activebackground=ROXO_CLARO, activeforeground=FUNDO)
    b.bind("<Enter>", lambda e: b.config(bg=ROXO_CLARO, fg=FUNDO))
    b.bind("<Leave>", lambda e: b.config(bg=cor, fg=letra))
    return b

def linha(pai, *itens):
    q = tk.Frame(pai, bg=pai["bg"])
    q.pack(fill="x", pady=3)
    for texto, acao in itens:
        botao(q, texto, acao).pack(side="left", expand=True, fill="x", padx=2)
    return q

def por(campo, valor):
    campo.delete(0, "end")
    campo.insert(0, valor)
    agendar_autosave()

def modelo(texto):
    tarefa.delete("1.0", "end")
    tarefa.insert("1.0", texto)
    agendar_autosave()

# topo
topo = tk.Frame(app, bg=FUNDO, padx=34, pady=14)
topo.pack(fill="x")
ponto = tk.Canvas(topo, width=56, height=56, bg=FUNDO, highlightthickness=0)
ponto.pack(side="left")
pena = ponto.create_polygon([0] * 6, smooth=True, outline="")
barbas = [ponto.create_line(0, 0, 0, 0, fill="#cfc6ff", width=1) for _ in range(7)]
haste = ponto.create_line(0, 0, 0, 0, fill="#efeaff", width=2, smooth=True)
titulos = tk.Frame(topo, bg=FUNDO)
titulos.pack(side="left", padx=10)
tk.Label(titulos, text="Vigília", bg=FUNDO, fg=TEXTO,
         font=("Segoe UI", 30, "bold")).pack(anchor="w")
tk.Label(titulos, text="sua ajudante de IA nos jogos", bg=FUNDO, fg=MUTED,
         font=("Segoe UI", 11)).pack(anchor="w")
botao(topo, "Como conectar?", ajuda, fonte=11).pack(side="right", pady=10)
tk.Frame(app, bg=ROXO, height=2).pack(fill="x", padx=34)

# área central com rolagem vertical (roda do mouse em qualquer lugar)
area_rolagem = tk.Frame(app, bg=FUNDO)
area_rolagem.pack(expand=True, fill="both")
tela_rolagem = tk.Canvas(area_rolagem, bg=FUNDO, highlightthickness=0, bd=0)
barra_rolagem = tk.Scrollbar(area_rolagem, orient="vertical",
                             command=tela_rolagem.yview,
                             bg=CARTAO2, troughcolor=FUNDO,
                             activebackground=ROXO, width=14)
tela_rolagem.configure(yscrollcommand=barra_rolagem.set)
barra_rolagem.pack(side="right", fill="y")
tela_rolagem.pack(side="left", expand=True, fill="both")
meio = tk.Frame(tela_rolagem, bg=FUNDO, padx=34, pady=16)
janela_meio = tela_rolagem.create_window((0, 0), window=meio, anchor="nw")

def _ajustar_rolagem(_evento=None):
    tela_rolagem.configure(scrollregion=tela_rolagem.bbox("all"))
    largura = tela_rolagem.winfo_width()
    if largura > 1:
        tela_rolagem.itemconfigure(janela_meio, width=largura)

meio.bind("<Configure>", _ajustar_rolagem)
tela_rolagem.bind("<Configure>", _ajustar_rolagem)

def _rolar_com_roda(evento):
    # caixas de texto rolam o próprio conteúdo; o resto rola a página
    if isinstance(evento.widget, tk.Text):
        return
    if getattr(evento, "delta", 0):
        passo = -1 if evento.delta > 0 else 1
    elif getattr(evento, "num", None) == 4:
        passo = -1
    elif getattr(evento, "num", None) == 5:
        passo = 1
    else:
        return
    tela_rolagem.yview_scroll(passo * 3, "units")

app.bind_all("<MouseWheel>", _rolar_com_roda)
app.bind_all("<Button-4>", _rolar_com_roda)
app.bind_all("<Button-5>", _rolar_com_roda)
meio.columnconfigure(0, weight=3, uniform="col")
meio.columnconfigure(1, weight=2, uniform="col")
esq = tk.Frame(meio, bg=FUNDO)
dire = tk.Frame(meio, bg=FUNDO)
esq.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
dire.grid(row=0, column=1, sticky="nsew", padx=(10, 0))

# esquerda: pasta de jogos + tarefa
c_jogos = cartao(esq, "1 · Pasta de jogos",
                 "Crie uma pasta com o nome que quiser, coloque dentro os atalhos "
                 "dos jogos que a IA vai upar pra você, e escolha a pasta aqui.")
q_pasta = tk.Frame(c_jogos, bg=CARTAO)
q_pasta.pack(fill="x")
pasta_entry = tk.Entry(q_pasta, **CAMPO)
pasta_entry.pack(side="left", fill="x", expand=True, ipady=6)
botao(q_pasta, "📁 Escolher pasta", escolher_pasta, ROXO, FUNDO).pack(side="left", padx=(8, 0))
botao(q_pasta, "↻ Atualizar", mostrar_jogos_pasta).pack(side="left", padx=(6, 0))
pasta_entry.bind("<KeyRelease>", lambda e: (mostrar_jogos_pasta(), agendar_autosave()))
caixa_jogos = tk.Frame(c_jogos, bg=CARTAO)
caixa_jogos.pack(fill="x", pady=(8, 0))
rotulo_jogo_escolhido = tk.Label(c_jogos, text="Nenhum jogo escolhido ainda",
                                 bg=CARTAO, fg=MUTED, font=("Segoe UI", 11, "bold"))
rotulo_jogo_escolhido.pack(anchor="w", pady=(10, 0))
linha(c_jogos, ("▶ Abrir jogo agora", abrir_jogo_escolhido))
btn_janelas = botao(c_jogos, "▸ Ou escolher uma janela já aberta", alternar_janelas)
btn_janelas.pack(fill="x", pady=(6, 0))
caixa_janelas_wrap = tk.Frame(c_jogos, bg=CARTAO)
janela_entry = tk.Entry(caixa_janelas_wrap, **CAMPO)
janela_entry.pack(fill="x", ipady=5, pady=(6, 4))
janela_entry.bind("<KeyRelease>", mostrar_janelas)
caixa_janelas = tk.Frame(caixa_janelas_wrap, bg=CARTAO)
caixa_janelas.pack(fill="x")

c_tarefa = cartao(esq, "2 · O que a IA vai fazer")
tarefa = tk.Text(c_tarefa, height=5, wrap="word", padx=10, pady=8, **CAMPO)
tarefa.pack(fill="x")
linha(c_tarefa, ("Olhar a tela", lambda: modelo("Olhe a tela e me diga o que vê, sem clicar.")),
      ("Pegar o trem", lambda: modelo("Pegue o próximo trem até: ")),
      ("Fazer missão", lambda: modelo("Complete a missão: ")))
q_tempos = tk.Frame(c_tarefa, bg=CARTAO)
q_tempos.pack(fill="x", pady=(6, 0))
for rot, campo_ref in (("Quando (agora ou HH:MM)", "hora"),
                       ("Tempo máximo livre (90, 1h30, 2h)", "minutos")):
    coluna = tk.Frame(q_tempos, bg=CARTAO)
    coluna.pack(side="left", expand=True, fill="x", padx=3)
    rotulo(coluna, rot)
    entrada = tk.Entry(coluna, **CAMPO)
    entrada.pack(fill="x", ipady=5)
    if campo_ref == "hora":
        hora = entrada; hora.insert(0, "agora")
    else:
        minutos = entrada; minutos.insert(0, "60")
linha(c_tarefa, *[(h, lambda h=h: por(hora, h)) for h in ("agora", "02:00", "03:00", "12:00")])
linha(c_tarefa, *[(f"{m} min", lambda m=m: por(minutos, str(m))) for m in (15, 30, 60, 120)])
linha(c_tarefa, ("★ Favoritar tarefa", favoritar), ("Limpar", limpar_tarefa))

# direita: conexão + agendar + controle + histórico
c_conexao = cartao(dire, "Conexão com a IA")
q_status = tk.Frame(c_conexao, bg=CARTAO)
q_status.pack(fill="x")
ponto_conexao = tk.Canvas(q_status, width=24, height=24, bg=CARTAO, highlightthickness=0)
ponto_conexao.pack(side="left")
rotulo_conexao = tk.Label(q_status, text="Verificando…", bg=CARTAO, fg=MUTED,
                          font=("Segoe UI", 12, "bold"))
rotulo_conexao.pack(side="left", padx=6)
detalhe_conexao = tk.Label(c_conexao, text="", bg=CARTAO, fg=MUTED,
                           font=("Segoe UI", 9), justify="left", anchor="w")
detalhe_conexao.pack(fill="x", pady=(6, 4))
rotulo(c_conexao, "Na hora marcada, usar")
ia = ttk.Combobox(c_conexao, state="readonly",
                  values=["Lembrete (grátis)", "Muse Code", "Claude Code"])
ia.current(0)
ia.pack(fill="x")
ia.bind("<<ComboboxSelected>>", lambda e: (atualizar_status_conexao(), agendar_autosave()))
linha(c_conexao, ("🔍 Testar conexão de novo", atualizar_status_conexao))
linha(c_conexao, ("Ligar no Claude Desktop", ligar_claude),
      ("Copiar configuração", copiar))
linha(c_conexao, ("+ Adicionar outro conector", novo_conector))

c_agendar = cartao(dire, "3 · Agendar")
q_inicio = tk.Frame(c_agendar, bg=CARTAO)
q_inicio.pack(fill="x", pady=2)
botao(q_inicio, "▶ INICIAR agora", iniciar_agora, VERDE, FUNDO, fonte=12).pack(
    side="left", expand=True, fill="x", padx=2)
botao(q_inicio, "🕐 AGENDAR", agendar, ROXO, FUNDO, fonte=12).pack(
    side="left", expand=True, fill="x", padx=2)
terminar_se_faltar_pouco = tk.BooleanVar(value=True)
tk.Checkbutton(c_agendar, text="Se faltar pouco, terminar a missão antes de sair",
               variable=terminar_se_faltar_pouco, bg=CARTAO, fg=TEXTO,
               selectcolor=CARTAO2, activebackground=CARTAO, activeforeground=TEXTO,
               font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))
linha(c_agendar, ("⏹ Parar", parar), ("Ver registro", ver_log))
rotulo_controle = tk.Label(c_agendar, text="Pronta — ninguém jogando ainda", bg=CARTAO,
                           fg=MUTED, font=("Segoe UI", 10, "bold"))
rotulo_controle.pack(anchor="w", pady=(8, 2))
q_controle = tk.Frame(c_agendar, bg=CARTAO)
q_controle.pack(fill="x", pady=3)
btn_assumir = botao(q_controle, "✋ Assumir o controle", assumir_controle, AMARELO, FUNDO)
btn_assumir.pack(side="left", expand=True, fill="x", padx=2)
btn_devolver = botao(q_controle, "↩ Devolver o controle", devolver_controle, VERDE, FUNDO)
btn_devolver.pack(side="left", expand=True, fill="x", padx=2)
rotulo_estimativa = tk.Label(c_agendar, text=texto_estimativa(), bg=CARTAO,
                             fg=ROXO_CLARO, font=("Segoe UI", 10, "bold"))
rotulo_estimativa.pack(anchor="w", pady=(6, 0))
texto_prog = tk.StringVar(value="")
tk.Label(c_agendar, textvariable=texto_prog, bg=CARTAO, fg=TEXTO,
         font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(4, 2))
barra_prog = ttk.Progressbar(c_agendar, style="Vigilia.Horizontal.TProgressbar",
                             maximum=100, value=0)
barra_prog.pack(fill="x", pady=(0, 2))
linha(c_agendar, ("Mostrar/ocultar barrinha", alternar_hotbar))

c_chat = cartao(esq, "💬 Chat com a IA",
                "Mande mensagem direto aqui. A IA responde neste chat e roda em "
                "segundo plano, sem abrir janela dela.")
chat_caixa = tk.Text(c_chat, height=8, wrap="word", padx=10, pady=8,
                     state="disabled", **CAMPO)
chat_caixa.pack(fill="x")
q_chat = tk.Frame(c_chat, bg=CARTAO)
q_chat.pack(fill="x", pady=(8, 0))
chat_entry = tk.Entry(q_chat, **CAMPO)
chat_entry.pack(side="left", fill="x", expand=True, ipady=6)
chat_entry.bind("<Return>", chat_enviar)
botao(q_chat, "Enviar", chat_enviar, ROXO, FUNDO).pack(side="left", padx=(8, 0))
chat_adicionar("Vigília", "Oi! Escolha o jogo na pasta, me diga o que fazer "
                          "e clique em INICIAR — ou converse comigo aqui.")

c_hist = cartao(dire, "Histórico e favoritos", "1 clique reaplica a tarefa.")
caixa_historico = tk.Frame(c_hist, bg=CARTAO)
caixa_historico.pack(fill="x")

for campo in (tarefa, hora, minutos):
    campo.bind("<KeyRelease>", agendar_autosave)

status = tk.StringVar(value="Pronta. Emergência: mouse no canto da tela.")
rodape = tk.Frame(app, bg="#12142a", padx=34, pady=10)
rodape.pack(fill="x", side="bottom")
tk.Label(rodape, textvariable=status, bg="#12142a", fg=ROXO_CLARO,
         font=("Segoe UI", 10, "bold"), wraplength=1400, justify="left").pack(anchor="w")

# restaurar autosave
salvo = _ler_prefs()
if salvo:
    if salvo.get("pasta"):
        pasta_entry.insert(0, salvo["pasta"])
    jogo_arquivo = salvo.get("jogo_arquivo", "") or ""
    jogo_nome = salvo.get("jogo_nome") or ""
    if jogo_nome and jogo_arquivo and Path(jogo_arquivo).exists():
        rotulo_jogo_escolhido.config(text=f"🎮 Jogo escolhido: {jogo_nome}", fg=VERDE)
    elif jogo_nome:
        jogo_arquivo = ""
        rotulo_jogo_escolhido.config(
            text=f"⚠ {jogo_nome} não está mais na pasta — escolha de novo", fg=AMARELO)
        jogo_nome = ""
    if salvo.get("tarefa"):
        tarefa.insert("1.0", salvo["tarefa"])
    if salvo.get("hora"):
        por(hora, salvo["hora"])
    if salvo.get("minutos"):
        por(minutos, salvo["minutos"])
    if salvo.get("ia") in ia["values"]:
        ia.set(salvo["ia"])
    if salvo.get("incompleta") and (salvo.get("tarefa") or salvo.get("pasta")):
        status.set("⚠ Tarefa incompleta restaurada do autosave — confira e clique em Agendar.")
_ultimo_snapshot = snapshot_campos()
mostrar_jogos_pasta()
mostrar_historico()
atualizar_botoes_controle()
atualizar_status_conexao()

def surgir(a=0.0):
    try:
        app.attributes("-alpha", min(a, 1.0))
    except tk.TclError:
        return
    if a < 1:
        app.after(25, surgir, a + 0.08)

def balancar(n=0):
    try:
        ang = math.sin(n / 16) * 0.28 + 0.55
        sobe = math.sin(n / 11) * 2.5
        def p(x, y):
            return (28 + x * math.cos(ang) - y * math.sin(ang),
                    29 + sobe + x * math.sin(ang) + y * math.cos(ang))
        forma = [(0, -25), (7, -18), (12, -8), (12, 3), (7, 13), (1, 18),
                 (-4, 15), (-10, 6), (-12, -4), (-8, -15), (-3, -21), (0, -25)]
        ponto.coords(pena, *[v for q in forma for v in p(*q)])
        cor = AMARELO if controle_usuario else VERDE if proc else ROXO
        ponto.itemconfig(pena, fill=cor)
        ponto.coords(haste, *p(0, -23), *p(1.5, -6), *p(1, 8), *p(-2, 24))
        for i, linha_b in enumerate(barbas):
            y = -17 + i * 4.6
            larg = 9.5 - abs(i - 2.6) * 1.7
            lado = 1 if i % 2 == 0 else -1
            ponto.coords(linha_b, *p(0.8, y), *p(lado * larg, y - 4.5))
    except Exception:
        pass
    try:
        app.after(40, balancar, n + 1)
    except Exception:
        pass

app.protocol("WM_DELETE_WINDOW",
             lambda: (salvar_autosave(incompleta=not proc and not inicio),
                      parar(), app.destroy()))
for funcao in (surgir, balancar):
    try:
        funcao()
    except Exception:
        pass
try:
    app.state("zoomed")
except tk.TclError:
    pass
app.bind("<F11>", lambda e: app.attributes(
    "-fullscreen", not app.attributes("-fullscreen")))
app.bind("<Escape>", lambda e: app.attributes("-fullscreen", False))
relogio()
app.mainloop()
