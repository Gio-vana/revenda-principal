"""Teste ponta a ponta da plataforma, pelo API Gateway.

Cadastra e edita veículos no software principal, confere que eles chegam ao serviço de vendas,
faz uma venda, efetiva pelo webhook e confere o status nos dois serviços. Também testa a
compensação (pagamento cancelado) e uma compra repetida.

Uso:
    python scripts/demo_e2e.py --url http://localhost:8080 --webhook-secret webhook-local
"""

import argparse
import sys
import time

import httpx


def esperar(descricao: str, condicao, tentativas: int = 30) -> None:
    for _ in range(tentativas):
        if condicao():
            print(f"   ok: {descricao}")
            return
        time.sleep(1)
    sys.exit(f"   FALHOU: {descricao}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--webhook-secret", required=True)
    parser.add_argument("--pausa", type=float, default=0, help="segundos entre os passos (para gravação)")
    args = parser.parse_args()
    api = httpx.Client(base_url=args.url, timeout=10)

    def passo(titulo: str) -> None:
        time.sleep(args.pausa)
        print(f"\n== {titulo}")

    def status_no_principal(veiculo_id: str) -> str:
        return api.get(f"/api/v1/veiculos/{veiculo_id}").json()["status"]

    def ids(lista: str) -> list[str]:
        return [v["id"] for v in api.get(f"/api/v1/veiculos/{lista}").json()]

    def pagar(codigo: str, status: str) -> httpx.Response:
        return api.post(
            "/api/v1/pagamentos/webhook",
            json={"codigo_pagamento": codigo, "status": status},
            headers={"X-Webhook-Secret": args.webhook_secret},
        )

    passo("1. Cadastro de veículos no software principal")
    novos = [
        {"marca": "Jeep", "modelo": "Compass Longitude", "ano": 2023, "cor": "Cinza", "preco": "165000"},
        {"marca": "Volkswagen", "modelo": "Polo Highline", "ano": 2022, "cor": "Branco", "preco": "92000"},
        {"marca": "Fiat", "modelo": "Argo Drive", "ano": 2021, "cor": "Vermelho", "preco": "68000"},
    ]
    veiculos = []
    for dados in novos:
        resposta = api.post("/api/v1/veiculos", json=dados)
        resposta.raise_for_status()
        veiculos.append(resposta.json())
        print(f"   {dados['marca']} {dados['modelo']}: R$ {dados['preco']} (id {veiculos[-1]['id'][:8]}...)")
    jeep, polo, argo = veiculos

    passo("2. Edição: o Polo baixou de preço")
    editado = api.patch(f"/api/v1/veiculos/{polo['id']}", json={"preco": "89500"}).json()
    print(f"   novo preço R$ {editado['preco']}, versão {editado['versao']}")

    passo("3. Os veículos chegam ao serviço de vendas (HTTP entre os serviços)")
    esperar("os 3 veículos aparecem em /veiculos/a-venda", lambda: {v["id"] for v in veiculos} <= set(ids("a-venda")))
    for v in api.get("/api/v1/veiculos/a-venda").json():
        print(f"   R$ {v['preco']:>10}  {v['marca']} {v['modelo']}")

    passo("4. Venda do Argo (CPF de quem comprou e data da venda)")
    venda = api.post(
        "/api/v1/vendas", json={"veiculo_id": argo["id"], "cpf": "529.982.247-25", "data_venda": "2026-12-15"}
    )
    venda.raise_for_status()
    venda = venda.json()
    print(f"   venda {venda['status']}, código do pagamento {venda['codigo_pagamento']}")
    esperar("o principal vê o Argo como RESERVADO", lambda: status_no_principal(argo["id"]) == "RESERVADO")
    repetida = api.post("/api/v1/vendas", json={"veiculo_id": argo["id"], "cpf": "11144477735"})
    print(f"   outra pessoa tenta comprar o mesmo carro: HTTP {repetida.status_code}")
    bloqueio = api.patch(f"/api/v1/veiculos/{argo['id']}", json={"preco": "1000"})
    print(f"   edição do carro reservado no principal: HTTP {bloqueio.status_code}")

    passo("5. Webhook: pagamento EFETUADO")
    print(f"   venda {pagar(venda['codigo_pagamento'], 'EFETUADO').json()['status']}")
    esperar("o principal vê o Argo como VENDIDO", lambda: status_no_principal(argo["id"]) == "VENDIDO")

    passo("6. Compensação: venda do Jeep com pagamento CANCELADO")
    venda_jeep = api.post("/api/v1/vendas", json={"veiculo_id": jeep["id"], "cpf": "11144477735"}).json()
    print(f"   venda {pagar(venda_jeep['codigo_pagamento'], 'CANCELADO').json()['status']}")
    esperar("o Jeep volta para a lista de veículos à venda", lambda: jeep["id"] in ids("a-venda"))
    esperar("o principal vê o Jeep A_VENDA de novo", lambda: status_no_principal(jeep["id"]) == "A_VENDA")

    passo("7. Listagens finais (do mais barato ao mais caro)")
    for lista in ("a-venda", "vendidos"):
        print(f"   {lista}:")
        for v in api.get(f"/api/v1/veiculos/{lista}").json():
            print(f"     R$ {v['preco']:>10}  {v['marca']} {v['modelo']}")

    print("\nTudo certo.")


if __name__ == "__main__":
    main()
