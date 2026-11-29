from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from fastapi import APIRouter, HTTPException, Query

from database import mongo_client

router = APIRouter(prefix="/reservas", tags=["Reservas"])

banco = mongo_client["flashsale"]
produtos = banco["produtos"]
reservas = banco["reservas"]

PRAZO_RESERVA = timedelta(minutes=3)

class ReservaCadastro(BaseModel):
    usuario_id: str = Field(min_length=1, max_length=100)
    produto_id: str
    quantidade: int = Field(ge=1, le=2**63 - 1, strict=True)


@router.post("", status_code=201)
def criar_reserva(dados: ReservaCadastro):
    usuario_id = dados.usuario_id.strip()
    if not usuario_id:
        raise HTTPException(status_code=422, detail="Informe o ID do usuário")

    if not ObjectId.is_valid(dados.produto_id):
        raise HTTPException(status_code=400, detail="ID de produto inválido")

    produto_id = ObjectId(dados.produto_id)

    def registrar_reserva(sessao):
        resultado = produtos.update_one(
            {
                "_id": produto_id,
                "estoque_disponivel": {"$gte": dados.quantidade},
            },
            {"$inc": {"estoque_disponivel": -dados.quantidade}},
            session=sessao,
        )

        if resultado.matched_count == 0:
            produto = produtos.find_one(
                {"_id": produto_id}, {"_id": 1}, session=sessao
            )
            if produto is None:
                raise HTTPException(status_code=404, detail="Produto não encontrado")

            raise HTTPException(status_code=409, detail="Estoque insuficiente")

        agora = datetime.now(timezone.utc)
        documento = {
            "usuario_id": usuario_id,
            "produto_id": produto_id,
            "quantidade": dados.quantidade,
            "situacao": "pendente",
            "criada_em": agora,
            "expira_em": agora + PRAZO_RESERVA,
        }

        resultado = reservas.insert_one(documento, session=sessao)
        return {
            "id": str(resultado.inserted_id),
            "usuario_id": documento["usuario_id"],
            "produto_id": str(documento["produto_id"]),
            "quantidade": documento["quantidade"],
            "situacao": documento["situacao"],
            "expira_em": documento["expira_em"],
        }

    with mongo_client.start_session() as sessao:
        return sessao.with_transaction(registrar_reserva)

def converter_id_reserva(reserva_id: str) -> ObjectId:
    if not ObjectId.is_valid(reserva_id):
        raise HTTPException(status_code=400, detail="ID de reserva inválido")

    return ObjectId(reserva_id)


def filtro_reserva_pendente(reserva_id: ObjectId) -> dict:
    return {
        "_id": reserva_id,
        "situacao": "pendente",
        "expira_em": {"$gt": datetime.now(timezone.utc)},
    }


def rejeitar_transicao(reserva_id: ObjectId, sessao=None) -> None:
    reserva = reservas.find_one(
        {"_id": reserva_id}, {"_id": 1}, session=sessao
    )
    if reserva is None:
        raise HTTPException(status_code=404, detail="Reserva não encontrada")

    raise HTTPException(
        status_code=409,
        detail="A reserva venceu ou já foi processada",
    )


@router.post("/{reserva_id}/confirmar")
def confirmar_reserva(reserva_id: str):
    identificador = converter_id_reserva(reserva_id)

    resultado = reservas.update_one(
        filtro_reserva_pendente(identificador),
        {"$set": {"situacao": "confirmada"}},
    )

    if resultado.matched_count == 0:
        rejeitar_transicao(identificador)

    return {"id": reserva_id, "situacao": "confirmada"}

@router.post("/{reserva_id}/cancelar")
def cancelar_reserva(reserva_id: str):
    identificador = converter_id_reserva(reserva_id)

    def registrar_cancelamento(sessao):
        reserva = reservas.find_one_and_update(
            filtro_reserva_pendente(identificador),
            {"$set": {"situacao": "cancelada"}},
            return_document=ReturnDocument.AFTER,
            session=sessao,
        )

        if reserva is None:
            rejeitar_transicao(identificador, sessao)

        resultado = produtos.update_one(
            {"_id": reserva["produto_id"]},
            {"$inc": {"estoque_disponivel": reserva["quantidade"]}},
            session=sessao,
        )

        if resultado.matched_count == 0:
            raise HTTPException(
                status_code=500,
                detail="O produto associado à reserva não foi encontrado",
            )

        return {"id": reserva_id, "situacao": "cancelada"}

    with mongo_client.start_session() as sessao:
        return sessao.with_transaction(registrar_cancelamento)

def reserva_para_resposta(documento):
    return {
        "id": str(documento["_id"]),
        "usuario_id": documento["usuario_id"],
        "produto_id": str(documento["produto_id"]),
        "quantidade": documento["quantidade"],
        "situacao": documento["situacao"],
        "criada_em": documento["criada_em"].replace(tzinfo=timezone.utc),
        "expira_em": documento["expira_em"].replace(tzinfo=timezone.utc),
    }


def paginar_reservas(filtro: dict, limite: int, apos: str | None):
    if apos is not None:
        if not ObjectId.is_valid(apos):
            raise HTTPException(status_code=400, detail="Cursor inválido")

        filtro["_id"] = {"$lt": ObjectId(apos)}

    documentos = list(
        reservas.find(filtro).sort("_id", -1).limit(limite + 1)
    )
    pagina = documentos[:limite]
    proximo_cursor = str(pagina[-1]["_id"]) if len(documentos) > limite else None

    return {
        "itens": [reserva_para_resposta(documento) for documento in pagina],
        "proximo_cursor": proximo_cursor,
    }


@router.get("/usuario/{usuario_id}")
def consultar_reservas_usuario(
    usuario_id: str,
    limite: int = Query(default=20, ge=1, le=100),
    apos: str | None = None,
):
    return paginar_reservas({"usuario_id": usuario_id}, limite, apos)


@router.get("/produto/{produto_id}")
def consultar_historico_produto(
    produto_id: str,
    limite: int = Query(default=20, ge=1, le=100),
    apos: str | None = None,
):
    if not ObjectId.is_valid(produto_id):
        raise HTTPException(status_code=400, detail="ID de produto inválido")

    identificador = ObjectId(produto_id)
    if produtos.find_one({"_id": identificador}, {"_id": 1}) is None:
        raise HTTPException(status_code=404, detail="Produto não encontrado")

    return paginar_reservas({"produto_id": identificador}, limite, apos)