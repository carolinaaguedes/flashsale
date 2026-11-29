import json
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen

produto_id = sys.argv[1]
largada = Barrier(2)


def tentar_reserva(usuario_id):
    dados = json.dumps({
        "usuario_id": usuario_id,
        "produto_id": produto_id,
        "quantidade": 1,
    }).encode("utf-8")

    requisicao = Request(
        "http://127.0.0.1:8000/reservas",
        data=dados,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    largada.wait()

    try:
        with urlopen(requisicao, timeout=15) as resposta:
            return usuario_id, resposta.status, resposta.read().decode("utf-8")
    except HTTPError as erro:
        return usuario_id, erro.code, erro.read().decode("utf-8")


with ThreadPoolExecutor(max_workers=2) as executor:
    resultados = executor.map(tentar_reserva, ["usuario-01", "usuario-02"])

    for usuario_id, status, corpo in resultados:
        print(usuario_id, status, corpo)