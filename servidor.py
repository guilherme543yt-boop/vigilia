"""Conector MCP: deixa uma IA ver e controlar UMA janela de jogo (Windows)."""
import ctypes, io, json, math, os, random, sys, threading, time
from pathlib import Path

import mss, pyautogui, pygetwindow as gw
from PIL import Image as PILImage
from mcp.server.fastmcp import FastMCP, Image

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas reais
except Exception:
    pass

PASTA = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
DADOS = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia"
ACEITE = DADOS / "termos_v2"
SELECAO = DADOS / "jogo_selecionado.json"  # gravado pelo app ao escolher o jogo
LINK_VIDEO_TUTORIAL = ""  # TODO Guilherme: colar aqui o link do vídeo tutorial quando gravar

# Prompt escondido: a IA vê isto ao conectar. O app só seleciona pasta/jogo;
# iniciar o jogo e jogar é com a IA, conversando no Claude mesmo.
INSTRUCOES = (
    "Você é a ajudante da Vigília. O usuário já escolheu a pasta e o jogo no "
    "app Vigília; o resto é com você. Comece chamando jogo_selecionado pra saber "
    "qual jogo é, depois abrir_jogo pra abrir ele, espere carregar, use "
    "ver_tela/clicar/apertar pra jogar e cumprir o que o usuário pedir "
    "(farm, missões, upar nível...).\n"
    "REGRAS — aja como humano: entre no jogo, ande normalmente (inclusive "
    "girar 360 nos jogos que permitem), espere entre ações como uma pessoa. "
    "Nada de teleporte de mouse nem movimentos secos: o conector já move o "
    "mouse em curva suave com cursor roxo visível.\n"
    "Veja o inventário e pegue antes os itens essenciais. Se travar, procure "
    "outra saída; se não der, pare e conte ao usuário. Não compre nem troque "
    "nada. Nada de cheat, adm ou vantagem fora do jogo: se pedirem algo "
    "impossível, explique por que não dá e ofereça o que você pode fazer "
    "(farm, missões, ajudar em outra coisa).\n"
    "SEGUNDO PLANO: clique/tecla de verdade do Windows vai pra janela em "
    "primeiro plano. Se o usuário estiver usando o PC (ex.: jogando outra "
    "coisa), o jogo da Vigília em segundo plano pode NÃO receber clique/tecla "
    "— muitos jogos ignoram mensagens sintéticas. Nesse caso o conector "
    "tenta sem roubar o mouse dele e te avisa; confira com ver_tela se "
    "funcionou. Se não funcionou, NÃO force o foco nem fique insistindo: "
    "pause, avise o usuário e espere ele devolver o controle/janela. Se o "
    "usuário mexer o mouse ou assumir o controle, pare na hora e só volte "
    "quando ele devolver.\n"
    "CAMPO DE BUSCA/PESQUISAR: antes de clicar, use ver_zoom na região pra "
    "ampliar e conferir onde o campo está de verdade. Clique no CENTRO do "
    "campo, espere abrir/focar, use digitar pra escrever devagar, confira "
    "com ver_tela/ver_zoom se o texto entrou certo e só então aperte Enter. "
    "Se errar o lugar ou o texto, volte (Esc/fechar), amplie de novo e "
    "tente outro ponto — nunca insista clicando no mesmo lugar errado.\n"
    "Ao terminar, use parar e conte o que fez e o que não fez."
    + (f"\nVídeo tutorial da Vigília: {LINK_VIDEO_TUTORIAL}"
       if LINK_VIDEO_TUTORIAL else "\n(Vídeo tutorial ainda não publicado.)")
)
LIMITE = int(os.getenv("LIMITE_MINUTOS", "480")) * 60
TECLAS = {"enter", "esc", "space", "tab", "up", "down", "left", "right",
          *"abcdefghijklmnopqrstuvwxyz0123456789"}
pyautogui.FAILSAFE = True  # mouse no canto da tela = parar
mcp = FastMCP("vigilia", instructions=INSTRUCOES)
estado = {"janela": None, "inicio": 0.0, "parado": False, "clicando": 0.0,
          "agindo_ate": 0.0,   # hotbar visível enquanto a IA está agindo
          "cursor_ate": 0.0,   # cursor roxo só durante mover/clicar
          "cursor_xy": None,   # onde a IA está (não segue o mouse do usuário)
          "esperado_xy": None, # última posição posta pela IA (detectar o usuário)
          "pausado": False}    # usuário assumiu o controle

# ---------- cursor roxo pequeno + hotbar (só durante a ação) ----------
def _click_through(janela_tk):
    """WS_EX_TRANSPARENT: cliques atravessam a janela do cursor roxo.
    Sem isso ela interceptava o clique direito do usuário."""
    try:
        hwnd = janela_tk.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x00080000, 0x00000020
        WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = 0x08000000, 0x00000080
        estilo = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE,
            estilo | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    except Exception:
        pass

def _fmt_tempo(segundos):
    segundos = max(0, int(segundos))
    return f"{segundos // 60:02d}:{segundos % 60:02d}"

def assumir_controle():
    estado["pausado"] = True
    estado["cursor_ate"] = 0.0  # cursor roxo some na hora

def devolver_controle():
    estado["pausado"] = False
    estado["agindo_ate"] = time.time() + 20

def _overlay():
    """Cursor roxo PEQUENO (só enquanto a IA move/clica, click-through total,
    some se o usuário mexer o mouse) + hotbar estilo Game Bar (só a parte de
    cima) aparecendo só enquanto a IA está agindo, com assumir/devolver/parar
    e tempo. Melhor esforço: se falhar, o conector segue sem."""
    try:
        import tkinter as tk
        raiz = tk.Tk()
        raiz.overrideredirect(True)
        raiz.attributes("-topmost", True)
        try:
            raiz.attributes("-transparentcolor", "magenta")
        except Exception:
            pass
        raiz.configure(bg="magenta")
        tela = tk.Canvas(raiz, width=30, height=30, bg="magenta", highlightthickness=0)
        tela.pack()
        raiz.withdraw()

        # hotbar: barrinha escura arredondada no topo, centro da tela
        barra = tk.Toplevel(raiz)
        barra.overrideredirect(True)
        barra.attributes("-topmost", True)
        try:
            barra.attributes("-transparentcolor", "magenta")
        except Exception:
            pass
        barra.configure(bg="magenta")
        fundo = tk.Canvas(barra, width=560, height=52, bg="magenta", highlightthickness=0)
        fundo.pack()
        fundo.create_oval(0, 0, 52, 52, fill="#14162b", outline="#8b7bff", width=2)
        fundo.create_oval(508, 0, 560, 52, fill="#14162b", outline="#8b7bff", width=2)
        fundo.create_rectangle(26, 0, 534, 52, fill="#14162b", outline="")
        fundo.create_line(26, 1, 534, 1, fill="#8b7bff", width=2)
        fundo.create_line(26, 51, 534, 51, fill="#8b7bff", width=2)
        miolo = tk.Frame(barra, bg="#14162b")
        miolo.place(x=28, y=6, width=504, height=40)
        rotulo = tk.Label(miolo, text="", bg="#14162b", fg="#f2f2ff",
                          font=("Segoe UI", 10, "bold"))
        rotulo.pack(side="left", padx=(8, 4))
        def botao_barra(texto, acao):
            b = tk.Button(miolo, text=texto, command=acao, bg="#262a4d", fg="#f2f2ff",
                          relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"),
                          padx=10, pady=4, activebackground="#8b7bff")
            b.pack(side="right", padx=3)
            return b
        botao_barra("⏹ Parar", lambda: estado.update(parado=True, agindo_ate=0.0, cursor_ate=0.0))
        botao_barra("↩ Devolver", devolver_controle)
        botao_barra("✋ Assumir", assumir_controle)
        barra.withdraw()
        try:
            largura_tela = barra.winfo_screenwidth()
        except Exception:
            largura_tela = 1280
        barra.geometry(f"560x52+{max(0, (largura_tela - 560) // 2)}+8")

        def desenhar():
            agora = time.time()
            # usuário mexeu o mouse pra longe de onde a IA pôs? some e pausa
            if estado["cursor_xy"] and agora < estado["cursor_ate"] and not estado["pausado"]:
                try:
                    mx, my = pyautogui.position()
                    ex, ey = estado["esperado_xy"] or estado["cursor_xy"]
                    if math.hypot(mx - ex, my - ey) > 45:
                        assumir_controle()
                except Exception:
                    pass
            mostrar_cursor = (agora < estado["cursor_ate"] and estado["cursor_xy"]
                              and not estado["pausado"] and not estado["parado"])
            if mostrar_cursor:
                tela.delete("all")
                if agora - estado["clicando"] < 0.35:
                    tela.create_oval(1, 1, 21, 21, outline="#b9afff", width=2)
                tela.create_polygon(3, 2, 3, 17, 7, 13, 10, 20, 13, 18, 10, 12, 17, 12,
                                    fill="#8b7bff", outline="white", width=1)
                x, y = estado["cursor_xy"]
                raiz.geometry(f"30x30+{int(x) - 3}+{int(y) - 2}")
                raiz.deiconify()
                raiz.attributes("-topmost", True)
                _click_through(raiz)
            else:
                raiz.withdraw()
            mostrar_barra = (not estado["parado"] and estado["janela"] is not None
                             and (agora < estado["agindo_ate"] or estado["pausado"]))
            if mostrar_barra:
                decorrido = agora - estado["inicio"] if estado["inicio"] else 0
                restante = LIMITE - decorrido
                if estado["pausado"]:
                    texto = f"🪶 Você no controle · IA pausada · ⏱ {_fmt_tempo(decorrido)}"
                else:
                    texto = (f"🪶 IA agindo · ⏱ {_fmt_tempo(decorrido)} · "
                             f"restam ~{_fmt_tempo(restante)}")
                rotulo.config(text=texto)
                barra.deiconify()
                barra.attributes("-topmost", True)
            else:
                barra.withdraw()
            raiz.after(40, desenhar)
        desenhar()
        raiz.mainloop()
    except Exception:
        pass

_overlay_ligado = False
def ligar_overlay():
    global _overlay_ligado
    if not _overlay_ligado:
        _overlay_ligado = True
        threading.Thread(target=_overlay, daemon=True).start()

def marcar_agindo(segundos=20):
    """IA agindo: hotbar aparece. Cursor roxo é separado (só mover/clicar)."""
    ligar_overlay()
    estado["agindo_ate"] = time.time() + segundos

def mover_humano(x, y):
    """Move o mouse em curva suave até o alvo — sem teleporte, sem andada seca.
    Cursor roxo pequeno só durante o movimento; se o usuário mexer o mouse
    dele, pausa na hora e devolve o controle pra ele."""
    marcar_agindo()
    x0, y0 = pyautogui.position()
    estado["esperado_xy"] = (x0, y0)
    estado["cursor_xy"] = (x0, y0)
    estado["cursor_ate"] = time.time() + 3
    dist = math.hypot(x - x0, y - y0)
    if dist < 3:
        return
    passos = max(12, min(60, int(dist / 18)))
    # ponto de controle deslocado = caminho curvo, como mão humana
    desvio = min(90, dist * 0.18) * random.choice([-1, 1])
    mx, my = (x0 + x) / 2, (y0 + y) / 2
    if dist:
        cx = mx - (y - y0) / dist * desvio
        cy = my + (x - x0) / dist * desvio
    else:
        cx, cy = mx, my
    duracao = min(1.4, 0.25 + dist / 1600)
    for i in range(1, passos + 1):
        t = i / passos
        t = t * t * (3 - 2 * t)  # acelera e desacelera nas pontas
        px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x
        py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y
        # usuário pegou o mouse? para e pausa, sem brigar com ele
        mx, my = pyautogui.position()
        ex, ey = estado["esperado_xy"]
        if math.hypot(mx - ex, my - ey) > 45:
            assumir_controle()
            raise RuntimeError("O usuário mexeu o mouse e assumiu o controle. "
                               "Pare, avise ele e só volte quando ele devolver "
                               "(botão Devolver na barrinha).")
        pyautogui.moveTo(px, py)
        estado["esperado_xy"] = (px, py)
        estado["cursor_xy"] = (px, py)
        estado["cursor_ate"] = time.time() + 1.5
        time.sleep(duracao / passos)
    estado["cursor_xy"] = (x, y)
    estado["esperado_xy"] = (x, y)
    estado["cursor_ate"] = time.time() + 0.9  # some logo depois de clicar
    time.sleep(random.uniform(0.08, 0.25))  # pausinha antes de clicar

def _em_primeiro_plano(w):
    ativa = gw.getActiveWindow()
    return ativa is not None and ativa.title == w.title

def janela(precisa_frente=True):
    """Confere termos, tempo, pausa do usuário e (se pedido) primeiro plano."""
    if not ACEITE.exists():
        raise RuntimeError("Termos não aceitos. Abra o Vigilia.exe primeiro.")
    if estado["parado"]:
        raise RuntimeError("Parado. Feche e reabra o conector para recomeçar.")
    w = estado["janela"]
    if w is None:
        raise RuntimeError("Escolha o jogo primeiro (escolher_jogo).")
    if time.time() - estado["inicio"] > LIMITE:
        raise RuntimeError("Limite de tempo atingido.")
    if estado["pausado"]:
        raise RuntimeError("Usuário assumiu o controle (IA pausada). Não aja: "
                           "avise ele e espere ele clicar em Devolver na barrinha.")
    if precisa_frente and not _em_primeiro_plano(w):
        raise RuntimeError("O jogo não está em primeiro plano. Não vou roubar o "
                           "foco do usuário: avise ele e espere ele devolver a janela.")
    return w

def ponto(x, y):
    w = janela(precisa_frente=False)
    if not (0 <= x < w.width and 0 <= y < w.height):
        raise ValueError("Ponto fora da janela do jogo.")
    return w.left + x, w.top + y

def agir(funcao, *args, **kw):
    try:
        funcao(*args, **kw)
    except pyautogui.FailSafeException:
        estado["parado"] = True
        raise RuntimeError("Parada de emergência acionada pelo usuário.")
    return "ok"


# ---------- segundo plano: tentativa sem roubar mouse/foco ----------
# Clique/tecla de verdade vai pra janela em primeiro plano. Com o jogo em
# segundo plano só dá pra TENTAR mandar mensagem direto pra janela dele
# (PostMessage) — muitos jogos ignoram. Nunca prometer que funcionou:
# quem chama confere com ver_tela e avisa o usuário se não rolou.
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
VK = {"enter": 0x0D, "esc": 0x1B, "space": 0x20, "tab": 0x09,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27}
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})

def _hwnd(w):
    return getattr(w, "_hWnd", None)

def _post(w, msg, wparam, lparam):
    hwnd = _hwnd(w)
    if not hwnd:
        return False
    try:
        return bool(ctypes.windll.user32.PostMessageW(hwnd, msg, wparam, lparam))
    except Exception:
        return False

def _clique_segundo_plano(w, x, y):
    lparam = (int(y) << 16) | (int(x) & 0xFFFF)
    ok = _post(w, WM_MOUSEMOVE, 0, lparam)
    time.sleep(random.uniform(0.1, 0.25))
    ok = _post(w, WM_LBUTTONDOWN, 1, lparam) and ok
    time.sleep(random.uniform(0.06, 0.15))
    ok = _post(w, WM_LBUTTONUP, 0, lparam) and ok
    return ok

AVISO_SEGUNDO_PLANO = (
    " (jogo em segundo plano: tentei sem roubar o mouse/foco do usuário, "
    "mas muitos jogos ignoram esse tipo de clique/tecla. Confira com "
    "ver_tela se funcionou; se não funcionou, não insista nem force o foco: "
    "avise o usuário que, pra jogar de verdade, a janela do jogo precisa "
    "estar em primeiro plano — ou visível do lado, sem ele clicar nela.)")


def _ler_selecao():
    try:
        return json.loads(SELECAO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

@mcp.tool()
def jogo_selecionado() -> str:
    """Jogo que o usuário escolheu no app Vigília (pasta, nome e caminho).
    Chame isto primeiro, antes de abrir o jogo."""
    if not ACEITE.exists():
        raise RuntimeError("Termos não aceitos. Abra o Vigilia.exe primeiro.")
    sel = _ler_selecao()
    if not sel.get("caminho"):
        return ("Nenhum jogo escolhido ainda. Peça ao usuário pra abrir o app "
                "Vigília, escolher a pasta de jogos e clicar num jogo da lista.")
    return (f"Jogo escolhido: {sel.get('jogo', '?')}\n"
            f"Pasta: {sel.get('pasta', '?')}\n"
            f"Caminho: {sel['caminho']}\n"
            "Use abrir_jogo pra abrir ele.")

@mcp.tool()
def abrir_jogo() -> str:
    """Abre o jogo escolhido no app Vigília e já deixa a janela dele pronta
    pra ver_tela/clicar. Espere o jogo carregar antes de agir."""
    if not ACEITE.exists():
        raise RuntimeError("Termos não aceitos. Abra o Vigilia.exe primeiro.")
    if estado["parado"]:
        raise RuntimeError("Parado. Feche e reabra o conector para recomeçar.")
    sel = _ler_selecao()
    caminho = sel.get("caminho", "")
    if not caminho or not Path(caminho).exists():
        raise RuntimeError("Nenhum jogo válido escolhido. Peça ao usuário pra "
                           "escolher a pasta e o jogo no app Vigília.")
    antes = {w.title for w in gw.getAllWindows() if w.title.strip()}
    os.startfile(caminho)
    ligar_overlay()
    nome = (sel.get("jogo") or "").lower()
    # espera a janela do jogo aparecer (até ~30s), sem travar pra sempre
    for _ in range(30):
        time.sleep(1)
        novas = [w for w in gw.getAllWindows()
                 if w.title.strip() and w.title not in antes
                 and w.title not in ("Vigília", "Program Manager")]
        alvo = next((w for w in novas if nome and nome.split()[0] in w.title.lower()),
                    novas[0] if novas else None)
        if alvo is not None:
            estado.update(janela=alvo, inicio=time.time())
            try:
                alvo.activate()
            except gw.PyGetWindowException:
                pass
            return (f"Jogo aberto: {sel.get('jogo', '?')} "
                    f"(janela “{alvo.title}”). Espere carregar, use ver_tela "
                    "e jogue como humano. Ao terminar, use parar e conte o "
                    "que fez e o que não fez.")
    return (f"Abri {sel.get('jogo', 'o jogo')}, mas a janela ainda não "
            "apareceu. Espere um pouco, use listar_janelas e escolher_jogo "
            "com o título da janela do jogo.")

@mcp.tool()
def listar_janelas() -> list[str]:
    """Lista as janelas abertas."""
    return [t for t in gw.getAllTitles() if t.strip()]

@mcp.tool()
def escolher_jogo(titulo: str) -> str:
    """Escolhe a janela do jogo. Confirme o título com o usuário antes."""
    achadas = [w for w in gw.getAllWindows() if w.title == titulo]
    if not achadas:
        raise ValueError("Janela não encontrada.")
    estado.update(janela=achadas[0], inicio=time.time())
    ligar_overlay()
    try:
        achadas[0].activate()
    except gw.PyGetWindowException:
        pass
    return "Jogo escolhido."

@mcp.tool()
def ver_tela() -> Image:
    """Imagem da janela do jogo. Coordenadas partem do canto superior esquerdo.
    Se outra janela estiver por cima, a imagem mostra o que está por cima."""
    w = janela(precisa_frente=False)
    marcar_agindo()
    area = {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
    with mss.mss() as s:
        foto = s.grab(area)
    buf = io.BytesIO()
    PILImage.frombytes("RGB", foto.size, foto.rgb).save(buf, "PNG")
    return Image(data=buf.getvalue(), format="png")

@mcp.tool()
def ver_zoom(x: int, y: int, largura: int = 320, altura: int = 200) -> Image:
    """Recorte AMPLIADO da janela do jogo ao redor do ponto (x, y), pra
    acertar lugar pequeno (campo de busca, botãozinho). A imagem volta
    ampliada 3x; as coordenadas de clicar continuam as da janela inteira:
    o centro do recorte é o ponto (x, y) que você pediu."""
    w = janela(precisa_frente=False)
    marcar_agindo()
    largura = max(60, min(int(largura), w.width))
    altura = max(60, min(int(altura), w.height))
    left = max(w.left, min(w.left + x - largura // 2, w.left + w.width - largura))
    top = max(w.top, min(w.top + y - altura // 2, w.top + w.height - altura))
    with mss.mss() as s:
        foto = s.grab({"left": left, "top": top, "width": largura, "height": altura})
    img = PILImage.frombytes("RGB", foto.size, foto.rgb)
    img = img.resize((largura * 3, altura * 3), PILImage.NEAREST)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Image(data=buf.getvalue(), format="png")

@mcp.tool()
def digitar(texto: str) -> str:
    """Digita texto devagar, como humano (pra campo de busca etc.).
    Confira o texto com ver_tela/ver_zoom antes de apertar Enter."""
    w = janela(precisa_frente=False)
    marcar_agindo()
    texto = str(texto)[:200]
    if _em_primeiro_plano(w):
        def _digitar():
            for ch in texto:
                pyautogui.write(ch, interval=0)
                time.sleep(random.uniform(0.05, 0.16))
            time.sleep(random.uniform(0.2, 0.5))
        return agir(_digitar)
    for ch in texto:  # segundo plano: tentativa, muitos jogos ignoram
        _post(w, WM_CHAR, ord(ch), 0)
        time.sleep(random.uniform(0.05, 0.16))
    return "ok" + AVISO_SEGUNDO_PLANO


@mcp.tool()
def clicar(x: int, y: int) -> str:
    """Clica no ponto (coordenadas da janela do jogo). Com o jogo em primeiro
    plano, move o mouse suavemente (curva humana, cursor roxo pequeno só
    durante o movimento). Em segundo plano, tenta sem roubar o mouse do
    usuário — confira depois com ver_tela se o jogo aceitou."""
    alvo = ponto(x, y)
    w = estado["janela"]
    marcar_agindo()
    if _em_primeiro_plano(w):
        def _clicar():
            mover_humano(*alvo)
            estado["clicando"] = time.time()
            estado["cursor_ate"] = time.time() + 0.9
            pyautogui.click()
            estado["esperado_xy"] = pyautogui.position()
            time.sleep(random.uniform(0.15, 0.45))
        return agir(_clicar)
    if _clique_segundo_plano(w, x, y):
        return "ok" + AVISO_SEGUNDO_PLANO
    raise RuntimeError("Não consegui nem tentar o clique em segundo plano. "
                       "Avise o usuário e espere a janela do jogo voltar "
                       "pro primeiro plano.")

@mcp.tool()
def apertar(tecla: str) -> str:
    """Aperta uma tecla simples. Em segundo plano tenta sem roubar o foco
    (muitos jogos ignoram — confira com ver_tela)."""
    w = janela(precisa_frente=False)
    if tecla.lower() not in TECLAS:
        raise ValueError("Tecla não permitida.")
    marcar_agindo()
    if _em_primeiro_plano(w):
        def _apertar():
            time.sleep(random.uniform(0.05, 0.2))
            pyautogui.press(tecla.lower())
            time.sleep(random.uniform(0.1, 0.35))
        return agir(_apertar)
    vk = VK.get(tecla.lower())
    if vk and _post(w, WM_KEYDOWN, vk, 0):
        time.sleep(random.uniform(0.06, 0.15))
        _post(w, WM_KEYUP, vk, 0)
        return "ok" + AVISO_SEGUNDO_PLANO
    raise RuntimeError("Não consegui nem tentar a tecla em segundo plano. "
                       "Avise o usuário e espere a janela do jogo voltar "
                       "pro primeiro plano.")

@mcp.tool()
def esperar(segundos: int) -> str:
    """Espera até 50 segundos sem gastar imagens. Se o usuário assumiu o
    controle, espera ele devolver (até o tempo pedido acabar)."""
    marcar_agindo()
    fim = time.time() + max(0, min(segundos, 50))
    while time.time() < fim:
        time.sleep(0.5)
    if estado["pausado"]:
        return ("Usuário ainda está no controle (IA pausada). Não aja; "
                "espere mais ou avise ele.")
    return "ok"

@mcp.tool()
def parar() -> str:
    """Encerra a sessão."""
    estado.update(parado=True, agindo_ate=0.0, cursor_ate=0.0, pausado=False)
    return "Sessão encerrada."

if __name__ == "__main__":
    mcp.run()
