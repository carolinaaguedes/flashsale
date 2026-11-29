try {
  rs.status()
} catch (erro) {
  if (erro.code !== 94) throw erro

  const resultado = rs.initiate({
    _id: "rs0",
    members: [{ _id: 0, host: "mongo:27017" }]
  })
  if (resultado.ok !== 1) throw new Error(JSON.stringify(resultado))
}

for (let tentativa = 0; tentativa < 60; tentativa++) {
  if (db.hello().isWritablePrimary) break
  sleep(1000)
}

if (!db.hello().isWritablePrimary) {
  throw new Error("O MongoDB não ficou pronto para receber escritas")
}

const flashsale = db.getSiblingDB("flashsale")

flashsale.reservas.createIndex(
  { usuario_id: 1, _id: -1 },
  { name: "reservas_por_usuario" }
)

flashsale.reservas.createIndex(
  { produto_id: 1, _id: -1 },
  { name: "reservas_por_produto" }
)

flashsale.reservas.createIndex(
  { situacao: 1, expira_em: 1, _id: 1 },
  { name: "reservas_por_situacao_e_expiracao" }
)

flashsale.produtos.createIndex(
  { _id: 1, estoque_disponivel: 1 },
  {
    name: "produtos_disponiveis_por_id",
    partialFilterExpression: { estoque_disponivel: { $gt: 0 } }
  }
)

print("MongoDB pronto e índices criados")