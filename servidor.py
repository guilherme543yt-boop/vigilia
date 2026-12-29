"""Conector MCP: deixa uma IA ver e controlar UMA janela de jogo (Windows)."""
import ctypes, io, os, sys, time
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
estado = {"janela": None, "inicio": 0.0, "parado": False}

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
    """Clica num ponto da janela do jogo."""
    return agir(pyautogui.click, *ponto(x, y))

@mcp.tool()
def apertar(tecla: str) -> str:
    """Aperta uma tecla simples."""
    janela()
    if tecla.lower() not in TECLAS:
        raise ValueError("Tecla não permitida.")
    return agir(pyautogui.press, tecla.lower())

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
