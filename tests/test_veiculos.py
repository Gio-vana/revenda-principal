import pytest


def test_cadastrar_veiculo(cadastrar):
    veiculo = cadastrar(marca=" Honda ", preco="89900.5")

    assert veiculo["marca"] == "Honda"
    assert veiculo["preco"] == "89900.50"
    assert veiculo["status"] == "A_VENDA"
    assert veiculo["versao"] == 1
    assert veiculo["venda_id"] is None


@pytest.mark.parametrize(
    "campos",
    [
        {"preco": "0"},
        {"preco": "-10"},
        {"preco": "10.999"},
        {"ano": 1800},
        {"ano": 3000},
        {"marca": ""},
        {"cor": "   "},
        {"extra": "x"},
    ],
)
def test_cadastro_invalido_retorna_422(client, campos):
    dados = {"marca": "Toyota", "modelo": "Corolla", "ano": 2022, "cor": "Prata", "preco": "100000.00", **campos}

    assert client.post("/api/v1/veiculos", json=dados).status_code == 422


def test_cadastro_sem_campo_obrigatorio_retorna_422(client):
    assert client.post("/api/v1/veiculos", json={"marca": "Toyota"}).status_code == 422


def test_editar_veiculo_parcialmente(client, cadastrar):
    veiculo = cadastrar()

    resposta = client.patch(f"/api/v1/veiculos/{veiculo['id']}", json={"preco": "95000", "cor": "Azul"})

    assert resposta.status_code == 200
    editado = resposta.json()
    assert editado["preco"] == "95000.00"
    assert editado["cor"] == "Azul"
    assert editado["modelo"] == "Corolla"
    assert editado["versao"] == 2


@pytest.mark.parametrize("corpo", [{}, {"preco": None}, {"ano": 3000}, {"status": "VENDIDO"}])
def test_edicao_invalida_retorna_422(client, cadastrar, corpo):
    veiculo = cadastrar()

    assert client.patch(f"/api/v1/veiculos/{veiculo['id']}", json=corpo).status_code == 422


def test_editar_veiculo_inexistente_retorna_404(client):
    assert client.patch("/api/v1/veiculos/nao-existe", json={"cor": "Azul"}).status_code == 404


@pytest.mark.parametrize("status", ["RESERVADO", "VENDIDO"])
def test_nao_edita_veiculo_em_venda_ou_vendido(client, cadastrar, informar_status, status):
    veiculo = cadastrar()
    informar_status(veiculo["id"], status)

    resposta = client.patch(f"/api/v1/veiculos/{veiculo['id']}", json={"preco": "1000"})

    assert resposta.status_code == 409


def test_consultar_veiculo(client, cadastrar):
    veiculo = cadastrar()

    assert client.get(f"/api/v1/veiculos/{veiculo['id']}").json()["id"] == veiculo["id"]
    assert client.get("/api/v1/veiculos/nao-existe").status_code == 404


def test_listar_veiculos_com_filtro_de_status(client, cadastrar, informar_status):
    disponivel = cadastrar(modelo="Disponivel")
    vendido = cadastrar(modelo="Vendido")
    informar_status(vendido["id"], "VENDIDO")

    todos = client.get("/api/v1/veiculos").json()
    vendidos = client.get("/api/v1/veiculos", params={"status": "VENDIDO"}).json()

    assert {v["id"] for v in todos} == {disponivel["id"], vendido["id"]}
    assert [v["id"] for v in vendidos] == [vendido["id"]]
