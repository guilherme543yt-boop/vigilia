"""Conector MCP: deixa uma IA ver e controlar UMA janela de jogo (Windows)."""
import ctypes, io, math, os, random, sys, threading, time
from pathlib import Path

import mss, pyautogui, pygetwindow as gw
from PIL import Image as PILImage
from mcp.server.fastmcp import FastMCP, Image

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas reais
except Exception:
    pass

PASTA = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
ACEITE = Path(os.getenv("APPDATA", str(Path.home()))) / "Vigilia" / "termos_v2"
LIMITE = int(os.getenv("LIMITE_MINUTOS", "480")) * 60
TECLAS = {"enter", "esc", "space", "tab", "up", "down", "left", "right",
          *"abcdefghijklmnopqrstuvwxyz0123456789"}
pyautogui.FAILSAFE = True  # mouse no canto da tela = parar
mcp = FastMCP("vigilia")
estado = {"janela": None, "inicio": 0.0, "parado": False, "clicando": 0.0}

# ---------- cursor roxo visível + movimento humano ----------
def _overlay_cursor():
    """Cursor roxo desenhado por cima da tela, seguindo o mouse real.
    Assim a pessoa vê onde a IA está clicando. Melhor esforço: se falhar, segue sem."""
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
        tela = tk.Canvas(raiz, width=64, height=64, bg="magenta", highlightthickness=0)
        tela.pack()
        def desenhar():
            tela.delete("all")
            clicando = time.time() - estado["clicando"] < 0.35
            if clicando:
                tela.create_oval(6, 6, 42, 42, outline="#b9afff", width=3)
            tela.create_polygon(8, 4, 8, 34, 16, 27, 21, 40, 27, 37, 22, 25, 34, 25,
                                fill="#8b7bff", outline="white", width=2)
            try:
                x, y = pyautogui.position()
                raiz.geometry(f"64x64+{x - 8}+{y - 4}")
                raiz.attributes("-topmost", True)
            except Exception:
                pass
            raiz.after(30, desenhar)
        desenhar()
        raiz.mainloop()
    except Exception:
        pass

_cursor_ligado = False
def ligar_cursor():
    global _cursor_ligado
    if not _cursor_ligado:
        _cursor_ligado = True
        threading.Thread(target=_overlay_cursor, daemon=True).start()

def mover_humano(x, y):
    """Move o mouse em curva suave até o alvo — sem teleporte, sem andada seca."""
    x0, y0 = pyautogui.position()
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
        pyautogui.moveTo(px, py)
        time.sleep(duracao / passos)
    time.sleep(random.uniform(0.08, 0.25))  # pausinha antes de clicar

def janela():
    """Confere termos, tempo e se o jogo escolhido está na frente."""
    if not ACEITE.exists():
        raise RuntimeError("Termos não aceitos. Abra o Vigilia.exe primeiro.")
    if estado["parado"]:
        raise RuntimeError("Parado. Feche e reabra o conector para recomeçar.")
    w = estado["janela"]
    if w is None:
        raise RuntimeError("Escolha o jogo primeiro (escolher_jogo).")
    if time.time() - estado["inicio"] > LIMITE:
        raise RuntimeError("Limite de tempo atingido.")
    ativa = gw.getActiveWindow()
    if ativa is None or ativa.title != w.title:
        raise RuntimeError("O jogo não está em primeiro plano. Não vou agir.")
    return w

def ponto(x, y):
    w = janela()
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
    ligar_cursor()
    try:
        achadas[0].activate()
    except gw.PyGetWindowException:
        pass
    return "Jogo escolhido."

@mcp.tool()
def ver_tela() -> Image:
    """Imagem da janela do jogo. Coordenadas partem do canto superior esquerdo."""
    w = janela()
    area = {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
    with mss.mss() as s:
        foto = s.grab(area)
    buf = io.BytesIO()
    PILImage.frombytes("RGB", foto.size, foto.rgb).save(buf, "PNG")
    return Image(data=buf.getvalue(), format="png")

@mcp.tool()
def clicar(x: int, y: int) -> str:
    """Move o mouse suavemente (curva humana, sem teleporte) e clica no ponto."""
    alvo = ponto(x, y)
    ligar_cursor()
    def _clicar():
        mover_humano(*alvo)
        estado["clicando"] = time.time()
        pyautogui.click()
        time.sleep(random.uniform(0.15, 0.45))
    return agir(_clicar)

@mcp.tool()
def apertar(tecla: str) -> str:
    """Aperta uma tecla simples."""
    janela()
    if tecla.lower() not in TECLAS:
        raise ValueError("Tecla não permitida.")
    def _apertar():
        time.sleep(random.uniform(0.05, 0.2))
        pyautogui.press(tecla.lower())
        time.sleep(random.uniform(0.1, 0.35))
    return agir(_apertar)

@mcp.tool()
def esperar(segundos: int) -> str:
    """Espera até 50 segundos sem gastar imagens."""
    time.sleep(max(0, min(segundos, 50)))
    return "ok"

@mcp.tool()
def parar() -> str:
    """Encerra a sessão."""
    estado["parado"] = True
    return "Sessão encerrada."

if __name__ == "__main__":
    mcp.run()
