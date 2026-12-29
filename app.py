import ctypes, datetime as dt, json, os, re, shutil, subprocess, sys
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from pathlib import Path
import math, unicodedata
import pygetwindow as gw

CONGELADO = getattr(sys, "frozen", False)
PASTA = Path(sys.executable if CONGELADO else __file__).parent
AQUI = Path(getattr(sys, "_MEIPASS", PASTA))
DADOS = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia"
DADOS.mkdir(parents=True, exist_ok=True)
ACEITE, PREFS = DADOS / "termos_v2", DADOS / "preferencias.json"

# ---------- captura de erro: nunca fechar calado ----------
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
jogo_selecionado = ""          # título real da janela clicada na lista
controle_usuario = False       # True = você assumiu; IA pausada
pausado_desde = None
restante_pausado = None        # tempo que faltava p/ começar, quando pausado
_save_job = None
_ultimo_snapshot = None
estimativa_min = None   # estimativa (min) de quanto a IA vai demorar
inicio_real = None      # quando a IA começou de verdade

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
    try:
        texto_termos = (AQUI / "TERMOS.md").read_text(encoding="utf-8")
    except OSError:
        texto_termos = "Termos de uso da Vigilia: bots em jogos online podem causar banimento. Use por sua conta e risco."
    caixa.insert("1.0", texto_termos.replace("**", "").replace("# ", ""))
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

def normalizar(texto):
    """Minúsculas e sem acentos, pra "roblox" achar "Roblox Player"."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto.lower())
                   if not unicodedata.combining(c))

def coletar_janelas():
    nomes.clear()
    for titulo in gw.getAllTitles():
        if titulo.strip() and titulo != "Vigília" and titulo != "Program Manager":
            n = nome(titulo)
            base, k = n, 2
            while n in nomes:
                n = f"{base} ({k})"; k += 1
            nomes[n] = titulo
    return nomes

def pontuar(busca, candidato):
    """Quanto maior, melhor o casamento. -1 = não casa."""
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
    if any(p in c for p in pedacos if len(p) > 2):
        return 20
    return -1

def resultados_busca(busca, limite=8):
    coletar_janelas()
    achados = [(pontuar(busca, n), n) for n in nomes]
    achados = sorted((a for a in achados if a[0] >= 0), key=lambda a: (-a[0], a[1].lower()))
    return [n for _, n in achados[:limite]]

CORES_ICONE = ["#8b7bff", "#3fd0c9", "#ff7ba9", "#ffb84d", "#5dffa5", "#6db3ff", "#ff8a5c", "#c792ff"]

def desenhar_icone(canvas, texto):
    """Ícone da janela: inicial em círculo colorido (cor fixa por nome)."""
    cor = CORES_ICONE[sum(normalizar(texto).encode()) % len(CORES_ICONE)]
    canvas.delete("all")
    canvas.create_oval(2, 2, 26, 26, fill=cor, outline="")
    canvas.create_text(14, 14, text=(normalizar(texto).strip()[:1] or "?").upper(),
                       fill="#0e1020", font=("Segoe UI", 11, "bold"))

def selecionar_jogo(nome_exibido):
    global jogo_selecionado
    jogo_selecionado = nomes.get(nome_exibido, "")
    lista.delete(0, "end")
    lista.insert(0, nome_exibido)
    mostrar_resultados()
    status.set(f"Jogo selecionado: {nome_exibido}")
    agendar_autosave()

def mostrar_resultados(*_):
    """Lista clicável de janelas abaixo do campo, com ícone ao lado."""
    try:
        caixa = resultados
    except NameError:
        return
    for w in caixa.winfo_children():
        w.destroy()
    busca = lista.get()
    achados = resultados_busca(busca)
    lista.config(values=achados)
    if not achados:
        tk.Label(caixa, text="Nenhuma janela achada — abra o jogo e digite de novo.",
                 bg=caixa["bg"], fg="#ffb84d", font=("Segoe UI", 9)).pack(anchor="w", pady=2)
        return
    for n in achados:
        linha_r = tk.Frame(caixa, bg=CARTAO if nomes.get(n) == jogo_selecionado else caixa["bg"],
                           cursor="hand2")
        linha_r.pack(fill="x", pady=1)
        icone = tk.Canvas(linha_r, width=28, height=28, bg=linha_r["bg"], highlightthickness=0)
        icone.pack(side="left", padx=4, pady=2)
        desenhar_icone(icone, n)
        rot = tk.Label(linha_r, text=n, bg=linha_r["bg"], fg=TEXTO,
                       font=("Segoe UI", 10), anchor="w")
        rot.pack(side="left", fill="x", expand=True)
        for w in (linha_r, icone, rot):
            w.bind("<Button-1>", lambda e, n=n: selecionar_jogo(n))
            w.bind("<Enter>", lambda e, f=linha_r: f.config(bg=CARTAO))
            w.bind("<Leave>", lambda e, f=linha_r, n=n:
                   f.config(bg=CARTAO if nomes.get(n) == jogo_selecionado else caixa["bg"]))

def atualizar_janelas(*_):
    mostrar_resultados()

def achar_jogo():
    coletar_janelas()
    digitado = lista.get().strip()
    if jogo_selecionado and jogo_selecionado in nomes.values() and \
            pontuar(digitado, nome(jogo_selecionado)) >= 40:
        return jogo_selecionado
    achados = resultados_busca(digitado, limite=1)
    return nomes[achados[0]] if achados and digitado else ""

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

# ---------- autosave, histórico e favoritos ----------
def _ler_prefs():
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def _gravar_prefs(dados):
    """Escrita atômica: se o PC desligar no meio, o arquivo antigo sobrevive."""
    try:
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, PREFS)
    except OSError:
        pass

def snapshot_campos():
    try:
        return {"jogo": lista.get(), "tarefa": tarefa.get("1.0", "end").strip(),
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
    """Salva ~0,6s depois de parar de digitar."""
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
    if reg.get("jogo"):
        lista.delete(0, "end"); lista.insert(0, reg["jogo"]); mostrar_resultados()
    modelo(reg.get("tarefa", ""))
    if reg.get("hora"):
        por(hora, reg["hora"])
    if reg.get("minutos"):
        por(minutos, reg["minutos"])
    if reg.get("ia") in ia["values"]:
        ia.set(reg["ia"])
    status.set("Tarefa reaplicada do histórico/favoritos. Confira e clique em Agendar.")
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
        tk.Label(caixa, text="Nenhuma tarefa ainda.", bg=caixa["bg"], fg="#9a9ec7",
                 font=("Segoe UI", 9)).pack(anchor="w")
        return
    for prefixo, reg in itens[:8]:
        texto = f"{prefixo}{reg.get('jogo', '')} — {reg.get('tarefa', '')}"[:64]
        b = tk.Button(caixa, text=texto, anchor="w", relief="flat", cursor="hand2",
                      bg=caixa["bg"], fg=TEXTO, font=("Segoe UI", 9),
                      command=lambda r=reg: aplicar_registro(r))
        b.pack(fill="x", pady=1)
        b.bind("<Enter>", lambda e, b=b: b.config(bg=CARTAO))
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
    modelo("")
    lista.delete(0, "end")
    mostrar_resultados()
    status.set("Campos limpos.")
    agendar_autosave()

def testar_conector():
    """Confere se a IA escolhida existe neste PC, sem rodar nada."""
    escolha = ia.get()
    if escolha == "Lembrete (grátis)":
        return status.set("✔ Lembrete não precisa instalar nada — funciona sempre.")
    exe = shutil.which("muse" if escolha == "Muse Code" else "claude")
    if exe:
        status.set(f"✔ {escolha} encontrado neste PC: {exe}")
    else:
        status.set(f"✘ {escolha} não encontrado neste PC. Instale e faça login, "
                   "ou use o Lembrete (grátis).")

# ---------- assumir / devolver o controle ----------
def _pids_filhos(pid):
    """PIDs filhos via snapshot do Windows (sem dependência nova)."""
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
    """Pausa (ou retoma) o processo da IA e os filhos dela."""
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
            fg="#ffb84d" if controle_usuario else "#5dffa5" if proc else "#9a9ec7")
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
        status.set("✋ Você assumiu o controle. IA pausada — mouse e teclado são seus. "
                   "Clique em Devolver pra ela continuar.")
    elif inicio:
        restante_pausado = max(inicio - pausado_desde, dt.timedelta(0))
        status.set("✋ Você assumiu o controle. A tarefa agendada está pausada e "
                   "não vai começar até você devolver.")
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
            fim += pausa  # tempo pausado não conta no limite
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
    """Tempo livre: aceita 90, 45min, 2h, 1h30, 1:30. Devolve timedelta ou None."""
    t = normalizar(str(texto)).replace(" ", "")
    m = re.fullmatch(r"(\d+):(\d{1,2})", t)
    if m:
        return dt.timedelta(hours=int(m.group(1)), minutes=int(m.group(2)))
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)(?:min|m)?)?", t)
    if m and (m.group(1) or m.group(2)):
        total = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
        if total > 0:
            return dt.timedelta(minutes=total)
    return None

def estimar_minutos(texto_tarefa, limite_min):
    """Chute honesto pelo tamanho/complexidade do pedido, limitado ao tempo máximo."""
    palavras = len(texto_tarefa.split())
    base = 5 + palavras * 0.6
    if any(k in normalizar(texto_tarefa) for k in
           ("missao", "farm", "grind", "nivel", "level", "complet", "todos", "todas")):
        base *= 1.8
    return max(2, min(round(base), limite_min))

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
    if inicio and estimativa_min:
        return f"⏱ Estimativa: ~{estimativa_min} min de tarefa"
    if estimativa_min:
        return f"⏱ Estimativa: ~{estimativa_min} min"
    return "⏱ Estimativa: aparece ao agendar"

def agendar():
    global inicio, fim, pedido, ia_atual, estimativa_min
    if inicio or proc:
        return status.set("Já existe uma tarefa. Pare antes.")
    jogo, texto = achar_jogo(), tarefa.get("1.0", "end").strip()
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
    if not jogo or not texto:
        return status.set("Escolha o jogo, e escreva a tarefa.")
    salvar_autosave(incompleta=False)
    registrar_historico()
    inicio, fim, ia_atual = quando, quando + duracao, ia.get()
    estimativa_min = estimar_minutos(texto, duracao.total_seconds() / 60)
    pedido = (f"Use o conector vigilia. Escolha a janela com título: {jogo}. Pesquise um guia atual. "
              f"Veja o inventário e pegue antes os itens essenciais. Se travar, procure outra saída; "
              f"se não der, pare. Não compre nem troque nada. Tarefa: {texto}. Ao terminar, use parar.")
    acordado(True)
    status.set(f"Começa {inicio:%d/%m %H:%M}. Para no máximo {fim:%H:%M}. "
               f"Estimativa da IA: ~{estimativa_min} min.")

def parar(motivo="Parado.", concluir=False):
    global proc, inicio, controle_usuario, pausado_desde, restante_pausado, inicio_real
    if proc and proc.poll() is None:
        if controle_usuario:
            _suspender_arvore(proc.pid, retomar=True)  # processo pausado não morre
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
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

def iniciar():
    global proc, inicio, inicio_real
    inicio_real = dt.datetime.now()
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
    status.set(f"🤖 IA no controle. Para no máximo {fim:%H:%M}.")
    atualizar_botoes_controle()

def atualizar_progresso():
    """Barra + contagem regressiva do tempo da tarefa."""
    try:
        agora = dt.datetime.now()
        if controle_usuario:
            texto_prog.set("✋ Pausado — você está no controle")
            barra_prog["value"] = barra_prog["value"]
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
    except (NameError, tk.TclError):
        pass
    try:
        rotulo_estimativa.config(text=texto_estimativa())
    except (NameError, tk.TclError):
        pass
    atualizar_hotbar()

def relogio():
    global _ultimo_snapshot
    agora = dt.datetime.now()
    snap = snapshot_campos()
    if snap is not None and snap != _ultimo_snapshot:
        agendar_autosave()  # pega colar/desfazer que o KeyRelease perde
    if not controle_usuario:
        if inicio and not proc and agora >= inicio:
            iniciar()
        elif proc and proc.poll() is not None:
            parar("✔ A IA encerrou. Confira o jogo." if proc.returncode == 0
                  else "Erro. Veja vigilia.log.", concluir=True)
        elif proc and fim and agora >= fim:
            parar("⏰ Limite de tempo atingido.", concluir=True)
    atualizar_progresso()
    app.after(1000, relogio)

# ---------- barrinha flutuante estilo Game Bar (só a parte de cima) ----------
hotbar = None
hotbar_extra = None
hotbar_rotulos = {}

def _botao_redondo(pai, simbolo, acao, cor="#262a45"):
    c = tk.Canvas(pai, width=38, height=38, bg="#14162a", highlightthickness=0, cursor="hand2")
    circulo = c.create_oval(2, 2, 36, 36, fill=cor, outline="")
    c.create_text(19, 19, text=simbolo, fill=TEXTO, font=("Segoe UI", 13, "bold"))
    c.bind("<Button-1>", lambda e: acao())
    c.bind("<Enter>", lambda e: c.itemconfig(circulo, fill=ROXO))
    c.bind("<Leave>", lambda e: c.itemconfig(circulo, fill=cor))
    c.pack(side="left", padx=3, pady=5)
    return c

def criar_hotbar():
    """Barrinha escura flutuante no topo, sempre visível, sem roubar o foco.
    Detalhes extras ficam escondidos até clicar no ⓘ."""
    global hotbar, hotbar_extra
    hotbar = tk.Toplevel(app)
    hotbar.overrideredirect(True)
    hotbar.attributes("-topmost", True)
    try:
        hotbar.attributes("-alpha", 0.94)
    except tk.TclError:
        pass
    hotbar.configure(bg="#14162a")
    largura = 560
    x = max((hotbar.winfo_screenwidth() - largura) // 2, 0)
    hotbar.geometry(f"{largura}x48+{x}+8")
    barra = tk.Frame(hotbar, bg="#14162a")
    barra.pack(fill="x")
    # pena mini
    mini = tk.Canvas(barra, width=34, height=38, bg="#14162a", highlightthickness=0)
    mini.pack(side="left", padx=(10, 2), pady=5)
    mini.create_polygon(17, 3, 25, 10, 26, 20, 20, 30, 15, 32, 9, 24, 9, 13,
                        smooth=True, fill=ROXO, outline="")
    mini.create_line(17, 5, 18, 20, 14, 36, fill="#efeaff", width=2, smooth=True)
    hotbar_rotulos["pena"] = mini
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
    # arrastar a barrinha pela parte vazia
    arrasto = {}
    def pegar(e):
        arrasto["x"], arrasto["y"] = e.x_root - hotbar.winfo_x(), e.y_root - hotbar.winfo_y()
    def mover(e):
        hotbar.geometry(f"+{e.x_root - arrasto['x']}+{e.y_root - arrasto['y']}")
    for w in (barra, hotbar_rotulos["relogio"], hotbar_rotulos["estimativa"]):
        w.bind("<Button-1>", pegar)
        w.bind("<B1-Motion>", mover)
    # painel extra OPCIONAL (escondido; só abre no ⓘ)
    hotbar_extra = tk.Frame(hotbar, bg="#14162a", padx=14, pady=8)
    hotbar_rotulos["extra"] = tk.Label(hotbar_extra, text="", bg="#14162a", fg=TEXTO,
                                       font=("Segoe UI", 10), justify="left", anchor="w",
                                       wraplength=520)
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
        hotbar.geometry(f"{hotbar.winfo_width()}x48")
    else:
        hotbar_extra.pack(fill="x")
        hotbar.geometry(f"{hotbar.winfo_width()}x190")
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
        hotbar_rotulos["extra"].config(text=(
            f"{estado}  •  {texto_estimativa()}\n"
            f"🎮 Jogo: {lista.get() or '—'}\n"
            f"📝 Tarefa: {tarefa.get('1.0', 'end').strip()[:90] or '—'}\n"
            f"⏳ Decorrido: {decorrido}  •  Restante (limite): {restante}  •  IA: {ia.get()}\n"
            f"{status.get()}"))
        hotbar.attributes("-topmost", True)
    except (NameError, tk.TclError):
        pass



if not termos():
    sys.exit()
app = tk.Tk()
app.title("Vigília")
app.configure(bg=FUNDO, padx=36, pady=18)
try:
    app.attributes("-alpha", 0.0)
except tk.TclError:
    pass
estilo = ttk.Style()
estilo.theme_use("clam")
estilo.configure("TCombobox", fieldbackground=CARTAO, foreground=TEXTO, background=CARTAO, arrowcolor=TEXTO)
estilo.map("TCombobox", fieldbackground=[("readonly", CARTAO)], foreground=[("readonly", TEXTO)])
CAMPO = dict(bg=CARTAO, fg=TEXTO, insertbackground=TEXTO, relief="flat", font=("Segoe UI", 10))

def rotulo(texto):
    tk.Label(pai, text=texto, bg=pai["bg"], fg=TEXTO, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(10, 3))

def botao(pai, texto, acao, cor=CARTAO, letra=TEXTO):
    b = tk.Button(pai, text=texto, command=acao, bg=cor, fg=letra, relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), pady=5, padx=8)
    b.bind("<Enter>", lambda e: b.config(bg="#b9afff", fg=FUNDO))
    b.bind("<Leave>", lambda e: b.config(bg=cor, fg=letra))
    return b

def linha(*itens):
    q = tk.Frame(pai, bg=pai["bg"])
    q.pack(fill="x", pady=3)
    for texto, acao in itens:
        botao(q, texto, acao).pack(side="left", expand=True, fill="x", padx=2)

def por(campo, valor):
    campo.delete(0, "end")
    campo.insert(0, valor)
    agendar_autosave()

def modelo(texto):
    tarefa.delete("1.0", "end")
    tarefa.insert("1.0", texto)
    agendar_autosave()

topo = tk.Frame(app, bg=FUNDO)
topo.pack(fill="x")
ponto = tk.Canvas(topo, width=56, height=56, bg=FUNDO, highlightthickness=0)
ponto.pack(side="left")
pena = ponto.create_polygon([0] * 6, smooth=True, outline="")
barbas = [ponto.create_line(0, 0, 0, 0, fill="#cfc6ff", width=1) for _ in range(7)]
haste = ponto.create_line(0, 0, 0, 0, fill="#efeaff", width=2, smooth=True)
tk.Label(topo, text="Vigília", bg=FUNDO, fg=TEXTO, font=("Segoe UI", 30, "bold")).pack(side="left", padx=8)
tk.Label(topo, text="sua ajudante de IA nos jogos", bg=FUNDO, fg="#9a9ec7",
         font=("Segoe UI", 12)).pack(side="left", padx=4, pady=(14, 0))
botao(topo, "Como conectar?", ajuda).pack(side="right")
tk.Frame(app, bg=ROXO, height=2).pack(fill="x", pady=(10, 4))
meio = tk.Frame(app, bg=FUNDO)
meio.pack(expand=True, fill="both", pady=10)
esq = tk.Frame(meio, bg="#12142a", padx=26, pady=18)
dire = tk.Frame(meio, bg="#12142a", padx=26, pady=18)
esq.pack(side="left", expand=True, fill="both", padx=(0, 14))
dire.pack(side="left", expand=True, fill="both", padx=(14, 0))
pai = esq
rotulo("Jogo (digite pra buscar — ex.: roblox — e clique no resultado)")
lista = ttk.Combobox(pai, width=72, postcommand=atualizar_janelas)
lista.pack(fill="x")
resultados = tk.Frame(pai, bg=pai["bg"])
resultados.pack(fill="x", pady=(2, 4))
lista.bind("<KeyRelease>", lambda e: (mostrar_resultados(), agendar_autosave()))
lista.bind("<FocusIn>", mostrar_resultados)
lista.bind("<<ComboboxSelected>>", lambda e: selecionar_jogo(lista.get()))
rotulo("O que fazer")
tarefa = tk.Text(pai, height=7, width=66, **CAMPO)
tarefa.pack(fill="x")
linha(("Olhar a tela", lambda: modelo("Olhe a tela e me diga o que vê, sem clicar.")),
      ("Pegar o trem", lambda: modelo("Pegue o próximo trem até: ")),
      ("Fazer missão", lambda: modelo("Complete a missão: ")))
rotulo("Quando (agora ou HH:MM)")
hora = tk.Entry(pai, **CAMPO)
hora.insert(0, "agora")
hora.pack(fill="x", ipady=3)
linha(*[(h, lambda h=h: por(hora, h)) for h in ("agora", "02:00", "03:00", "12:00")])
rotulo("Tempo máximo — livre (ex.: 90, 45min, 1h30, 2h)")
minutos = tk.Entry(pai, **CAMPO)
minutos.insert(0, "60")
minutos.pack(fill="x", ipady=3)
linha(*[(f"{m} min", lambda m=m: por(minutos, str(m))) for m in (15, 30, 60, 120)])
linha(("★ Favoritar tarefa", favoritar), ("Limpar", limpar_tarefa))
pai = dire
rotulo("Na hora marcada, usar")
ia = ttk.Combobox(pai, state="readonly", values=["Lembrete (grátis)", "Muse Code", "Claude Code"])
ia.current(0)
ia.pack(fill="x", pady=(0, 8))
botao(pai, "▶  Agendar", agendar, ROXO, FUNDO).pack(fill="x", pady=2)
linha(("Parar", parar), ("Ver registro", ver_log))
rotulo("Controle")
rotulo_controle = tk.Label(pai, text="Pronta — ninguém jogando ainda", bg=pai["bg"],
                           fg="#9a9ec7", font=("Segoe UI", 10, "bold"))
rotulo_controle.pack(anchor="w", pady=(0, 2))
q_controle = tk.Frame(pai, bg=pai["bg"])
q_controle.pack(fill="x", pady=3)
btn_assumir = botao(q_controle, "✋ Assumir o controle", assumir_controle, "#ffb84d", FUNDO)
btn_assumir.pack(side="left", expand=True, fill="x", padx=2)
btn_devolver = botao(q_controle, "↩ Devolver o controle", devolver_controle, "#5dffa5", FUNDO)
btn_devolver.pack(side="left", expand=True, fill="x", padx=2)
rotulo_estimativa = tk.Label(pai, text=texto_estimativa(), bg=pai["bg"], fg="#cfc6ff",
                             font=("Segoe UI", 10, "bold"))
rotulo_estimativa.pack(anchor="w", pady=(4, 0))
texto_prog = tk.StringVar(value="")
tk.Label(pai, textvariable=texto_prog, bg=pai["bg"], fg=TEXTO,
         font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(6, 2))
estilo.configure("Vigilia.Horizontal.TProgressbar", troughcolor=CARTAO,
                 background=ROXO, bordercolor=CARTAO, lightcolor=ROXO, darkcolor=ROXO)
barra_prog = ttk.Progressbar(pai, style="Vigilia.Horizontal.TProgressbar",
                             maximum=100, value=0)
barra_prog.pack(fill="x", pady=(0, 4))
rotulo("Conectores")
linha(("Ligar no Claude Desktop", ligar_claude), ("Copiar configuração", copiar))
linha(("+ Adicionar outro conector", novo_conector))
linha(("Testar conector / IA", testar_conector), ("Mostrar/ocultar barrinha", alternar_hotbar))
rotulo("Histórico e favoritos (1 clique reaplica)")
caixa_historico = tk.Frame(pai, bg=pai["bg"])
caixa_historico.pack(fill="x")
for campo in (tarefa, hora, minutos):
    campo.bind("<KeyRelease>", agendar_autosave)
ia.bind("<<ComboboxSelected>>", agendar_autosave)
status = tk.StringVar(value="Pronta. Emergência: mouse no canto da tela.")
tk.Label(dire, textvariable=status, bg=dire["bg"], fg=ROXO, wraplength=460,
         font=("Segoe UI", 10, "bold")).pack(pady=10, anchor="w")
salvo = _ler_prefs()
if salvo:
    if salvo.get("jogo"):
        lista.delete(0, "end"); lista.insert(0, salvo["jogo"])
    if salvo.get("tarefa"):
        tarefa.delete("1.0", "end"); tarefa.insert("1.0", salvo["tarefa"])
    if salvo.get("hora"):
        por(hora, salvo["hora"])
    if salvo.get("minutos"):
        por(minutos, salvo["minutos"])
    if salvo.get("ia") in ia["values"]:
        ia.set(salvo["ia"])
    if salvo.get("incompleta") and (salvo.get("tarefa") or salvo.get("jogo")):
        status.set("⚠ Tarefa incompleta restaurada do autosave — confira e clique em Agendar.")
_ultimo_snapshot = snapshot_campos()
mostrar_resultados()
mostrar_historico()
atualizar_botoes_controle()

def surgir(a=0.0):
    try:
        app.attributes("-alpha", min(a, 1.0))
    except tk.TclError:
        return
    if a < 1:
        app.after(25, surgir, a + 0.08)

def balancar(n=0):
    """Pena flutuando: balanca de leve e sobe/desce, como icone vivo."""
    try:
        ang = math.sin(n / 16) * 0.28 + 0.55
        sobe = math.sin(n / 11) * 2.5
        def p(x, y):
            return (28 + x * math.cos(ang) - y * math.sin(ang),
                    29 + sobe + x * math.sin(ang) + y * math.cos(ang))
        forma = [(0, -25), (7, -18), (12, -8), (12, 3), (7, 13), (1, 18),
                 (-4, 15), (-10, 6), (-12, -4), (-8, -15), (-3, -21), (0, -25)]
        ponto.coords(pena, *[v for q in forma for v in p(*q)])
        cor = "#ffb84d" if controle_usuario else "#5dffa5" if proc else ROXO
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

app.protocol("WM_DELETE_WINDOW", lambda: (salvar_autosave(incompleta=not proc and not inicio), parar(), app.destroy()))
try:
    surgir()
except Exception:
    pass
try:
    balancar()
except Exception:
    pass
try:
    criar_hotbar()
except Exception:
    pass  # barrinha e enfeite: a janela principal abre sem ela
try:
    app.state("zoomed")
except tk.TclError:
    pass
def _alternar_tela_cheia():
    try:
        app.attributes("-fullscreen", not app.attributes("-fullscreen"))
    except tk.TclError:
        pass
def _sair_tela_cheia():
    try:
        app.attributes("-fullscreen", False)
    except tk.TclError:
        pass
app.bind("<F11>", lambda e: _alternar_tela_cheia())
app.bind("<Escape>", lambda e: _sair_tela_cheia())
relogio()
app.mainloop()
