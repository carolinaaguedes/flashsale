import json

from redis.exceptions import RedisError
from bson import ObjectId
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, Query

from database import mongo_client, redis_client

router = APIRouter(prefix="/produtos", tags=["Produtos"])
produtos = mongo_client["flashsale"]["produtos"]

TTL_CATALOGO_SEGUNDOS = 60

class ProdutoCadastro(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    estoque_total: int = Field(ge=0, strict=True)


def produto_para_resposta(documento):
    return {
        "id": str(documento["_id"]),
        "nome": documento["nome"],
        "estoque_total": documento["estoque_total"],
        "estoque_disponivel": documento["estoque_disponivel"],
    }


@router.post("", status_code=201)
def cadastrar_produto(dados: ProdutoCadastro):
    nome = dados.nome.strip()
    if not nome:
        raise HTTPException(status_code=422, detail="Informe o nome do produto")

    documento = {
        "nome": nome,
        "estoque_total": dados.estoque_total,
        "estoque_disponivel": dados.estoque_total,
    }

    resultado = produtos.insert_one(documento)
    documento["_id"] = resultado.inserted_id
    return produto_para_resposta(documento)


@router.get("/{produto_id}")
def consultar_produto(produto_id: str):
    if not ObjectId.is_valid(produto_id):
        raise HTTPException(status_code=400, detail="ID de produto inválido")

    identificador = ObjectId(produto_id)
    chave = f"flashsale:produto:catalogo:{identificador}"

    catalogo = None
    try:
        valor = redis_client.get(chave)
        if valor is not None:
            catalogo = json.loads(valor)
    except (RedisError, ValueError):
        pass

    if catalogo is not None:
        estoque = produtos.find_one(
            {"_id": identificador},
            {"estoque_disponivel": 1},
        )
        if estoque is None:
            raise HTTPException(status_code=404, detail="Produto não encontrado")

        return produto_para_resposta({**catalogo, **estoque})

    documento = produtos.find_one({"_id": identificador})
    if documento is None:
        raise HTTPException(status_code=404, detail="Produto não encontrado")

    catalogo = {
        "nome": documento["nome"],
        "estoque_total": documento["estoque_total"],
    }
    try:
        redis_client.set(chave, json.dumps(catalogo), ex=TTL_CATALOGO_SEGUNDOS)
    except RedisError:
        pass

    return produto_para_resposta(documento)

@router.get("")
def listar_produtos(
    somente_disponiveis: bool = False,
    limite: int = Query(default=20, ge=1, le=100),
    apos: str | None = None,
):
    filtro = {}

    if somente_disponiveis:
        filtro["estoque_disponivel"] = {"$gt": 0}

    if apos is not None:
        if not ObjectId.is_valid(apos):
            raise HTTPException(status_code=400, detail="Cursor inválido")
        filtro["_id"] = {"$gt": ObjectId(apos)}

    documentos = list(
        produtos.find(filtro).sort("_id", 1).limit(limite + 1)
    )
    pagina = documentos[:limite]

    proximo_cursor = None
    if len(documentos) > limite:
        proximo_cursor = str(pagina[-1]["_id"])

    return {
        "itens": [produto_para_resposta(documento) for documento in pagina],
        "proximo_cursor": proximo_cursor,
    }