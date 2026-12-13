import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Base
from app.main import create_app

TOKEN_SERVICO = "token-de-teste"


class VendasFalso:
    """Faz o papel do serviço de vendas nas chamadas HTTP que este serviço faz."""

    def __init__(self) -> None:
        self.recebidas: list[httpx.Request] = []
        self.respostas: list[int | Exception] = []  # fila de respostas; vazia = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.recebidas.append(request)
        resposta = self.respostas.pop(0) if self.respostas else 200
        if isinstance(resposta, Exception):
            raise resposta
        return httpx.Response(resposta, json={})


@pytest.fixture
def config(tmp_path) -> Settings:
    # Em CI, TEST_DATABASE_URL aponta para um PostgreSQL real
    url = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'teste.db'}")
    return Settings(_env_file=None, database_url=url, token_servico=TOKEN_SERVICO, outbox_intervalo_segundos=0)


@pytest.fixture
def vendas() -> VendasFalso:
    return VendasFalso()


@pytest.fixture
def app(config, vendas):
    aplicacao = create_app(config, transporte_vendas=httpx.MockTransport(vendas))
    yield aplicacao
    Base.metadata.drop_all(aplicacao.state.sessoes.kw["bind"])


@pytest.fixture
def client(app):
    with TestClient(app) as cliente:
        yield cliente


@pytest.fixture
def entregador(app):
    return app.state.entregador


@pytest.fixture
def servico() -> dict:
    return {"X-Token-Servico": TOKEN_SERVICO}


@pytest.fixture
def cadastrar(client):
    def _cadastrar(**campos) -> dict:
        dados = {"marca": "Toyota", "modelo": "Corolla", "ano": 2022, "cor": "Prata", "preco": "100000.00", **campos}
        resposta = client.post("/api/v1/veiculos", json=dados)
        assert resposta.status_code == 201, resposta.text
        return resposta.json()

    return _cadastrar


@pytest.fixture
def informar_status(client, servico):
    """Simula o serviço de vendas avisando a mudança de status de um veículo."""

    def _informar(veiculo_id: str, status: str, ocorrido_em: str = "2026-12-14T10:00:00+00:00", venda_id="v-1"):
        corpo = {"status": status, "venda_id": venda_id, "ocorrido_em": ocorrido_em}
        return client.put(f"/internal/veiculos/{veiculo_id}/status", json=corpo, headers=servico)

    return _informar
