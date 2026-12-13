import pytest


def test_status_informado_pelo_servico_de_vendas(client, cadastrar, informar_status):
    veiculo = cadastrar()

    resposta = informar_status(veiculo["id"], "RESERVADO", venda_id="venda-123")

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "RESERVADO"
    assert resposta.json()["venda_id"] == "venda-123"
    assert client.get(f"/api/v1/veiculos/{veiculo['id']}").json()["status"] == "RESERVADO"


def test_saga_completa_e_compensacao_refletidas(client, cadastrar, informar_status):
    veiculo = cadastrar()

    informar_status(veiculo["id"], "RESERVADO", "2026-12-14T10:00:00+00:00")
    informar_status(veiculo["id"], "A_VENDA", "2026-12-14T10:05:00+00:00")
    assert client.get(f"/api/v1/veiculos/{veiculo['id']}").json()["status"] == "A_VENDA"

    informar_status(veiculo["id"], "RESERVADO", "2026-12-14T11:00:00+00:00")
    informar_status(veiculo["id"], "VENDIDO", "2026-12-14T11:02:00+00:00")
    assert client.get(f"/api/v1/veiculos/{veiculo['id']}").json()["status"] == "VENDIDO"


def test_aviso_antigo_nao_sobrescreve_o_mais_novo(client, cadastrar, informar_status):
    veiculo = cadastrar()
    informar_status(veiculo["id"], "VENDIDO", "2026-12-14T11:00:00+00:00")

    resposta = informar_status(veiculo["id"], "RESERVADO", "2026-12-14T10:00:00+00:00")

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "VENDIDO"


def test_status_de_veiculo_inexistente_retorna_404(informar_status):
    assert informar_status("nao-existe", "RESERVADO").status_code == 404


def test_status_invalido_retorna_422(cadastrar, informar_status):
    assert informar_status(cadastrar()["id"], "ROUBADO").status_code == 422


@pytest.mark.parametrize("cabecalhos", [{}, {"X-Token-Servico": "errado"}])
def test_rota_interna_exige_token_de_servico(client, cadastrar, cabecalhos):
    veiculo = cadastrar()
    corpo = {"status": "VENDIDO", "venda_id": "v", "ocorrido_em": "2026-12-14T10:00:00+00:00"}

    resposta = client.put(f"/internal/veiculos/{veiculo['id']}/status", json=corpo, headers=cabecalhos)

    assert resposta.status_code == 401


def test_rota_interna_sem_token_configurado_retorna_503(app, client):
    app.state.config.token_servico = None
    corpo = {"status": "VENDIDO", "venda_id": "v", "ocorrido_em": "2026-12-14T10:00:00+00:00"}

    resposta = client.put("/internal/veiculos/x/status", json=corpo, headers={"X-Token-Servico": "x"})

    assert resposta.status_code == 503
