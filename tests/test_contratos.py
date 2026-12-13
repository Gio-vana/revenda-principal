"""Testes de contrato entre os dois serviços.

Os arquivos em contratos/ são iguais nos dois repositórios. Aqui conferimos os dois lados que
cabem a este serviço: o que ele envia ao serviço de vendas e o que ele recebe de lá.
"""

import json
from pathlib import Path

CONTRATOS = Path(__file__).parent.parent / "contratos"


def _contrato(nome: str) -> dict:
    return json.loads((CONTRATOS / f"{nome}.json").read_text(encoding="utf-8"))


def test_publica_veiculo_no_formato_do_contrato(cadastrar, entregador, vendas):
    contrato = _contrato("veiculo-publicado")
    veiculo = cadastrar()

    entregador.entregar_pendentes()

    requisicao = vendas.recebidas[0]
    corpo = json.loads(requisicao.content)
    assert requisicao.method == contrato["metodo"]
    assert requisicao.url.path == contrato["caminho"].format(veiculo_id=veiculo["id"])
    assert set(corpo) == set(contrato["campos"])
    assert isinstance(corpo["preco"], str)
    for cabecalho in contrato["cabecalhos"]:
        assert cabecalho in requisicao.headers


def test_aceita_o_exemplo_do_contrato_status_veiculo(client, cadastrar, servico):
    contrato = _contrato("status-veiculo")
    veiculo = cadastrar()
    caminho = contrato["caminho"].format(veiculo_id=veiculo["id"])

    resposta = client.request(contrato["metodo"], caminho, json=contrato["exemplo"], headers=servico)

    assert resposta.status_code == 200
    assert resposta.json()["status"] == contrato["exemplo"]["status"]


def test_recusa_campos_fora_do_contrato(client, cadastrar, servico):
    contrato = _contrato("status-veiculo")
    corpo = {**contrato["exemplo"], "campo_que_nao_existe": 1}

    resposta = client.put(f"/internal/veiculos/{cadastrar()['id']}/status", json=corpo, headers=servico)

    assert set(contrato["campos"]) == set(contrato["exemplo"])
    assert resposta.status_code == 422
