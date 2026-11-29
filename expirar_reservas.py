import logging
from datetime import datetime, timezone
from time import sleep

from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from database import mongo_client

banco = mongo_client["flashsale"]
produtos = banco["produtos"]
reservas = banco["reservas"]

TAMANHO_LOTE = 100
INTERVALO_SEGUNDOS = 5
log = logging.getLogger(__name__)


def expirar_reserva(reserva_id, agora):
    def registrar_expiracao(sessao):
        reserva = reservas.find_one_and_update(
            {
                "_id": reserva_id,
                "situacao": "pendente",
                "expira_em": {"$lte": agora},
            },
            {"$set": {"situacao": "expirada"}},
            return_document=ReturnDocument.AFTER,
            session=sessao,
        )

        if reserva is None:
            return False

        resultado = produtos.update_one(
            {"_id": reserva["produto_id"]},
            {"$inc": {"estoque_disponivel": reserva["quantidade"]}},
            session=sessao,
        )

        if resultado.matched_count == 0:
            raise RuntimeError(f"Produto ausente na reserva {reserva_id}")

        return True

    with mongo_client.start_session() as sessao:
        return sessao.with_transaction(registrar_expiracao)


def processar_lote():
    agora = datetime.now(timezone.utc)
    candidatas = list(
        reservas.find(
            {"situacao": "pendente", "expira_em": {"$lte": agora}},
            {"_id": 1},
        )
        .sort([("expira_em", 1), ("_id", 1)])
        .limit(TAMANHO_LOTE)
    )

    for candidata in candidatas:
        try:
            if expirar_reserva(candidata["_id"], agora):
                log.info("Reserva %s expirada", candidata["_id"])
        except (PyMongoError, RuntimeError):
            log.exception("Falha ao expirar a reserva %s", candidata["_id"])

    return len(candidatas)


def executar():
    reservas.create_index(
        [("situacao", 1), ("expira_em", 1), ("_id", 1)],
        name="reservas_por_situacao_e_expiracao",
    )
    log.info("Processo de expiração iniciado")

    while True:
        try:
            processar_lote()
        except PyMongoError:
            log.exception("Falha ao consultar reservas vencidas")

        sleep(INTERVALO_SEGUNDOS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        executar()
    except KeyboardInterrupt:
        log.info("Processo de expiração encerrado")
    finally:
        mongo_client.close()