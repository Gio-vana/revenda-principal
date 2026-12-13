"""Comunicação com o serviço de vendas: outbox, novas tentativas e circuit breaker."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app import db
from app.models import EventoSaida
from app.resiliencia import CircuitBreaker, EstadoCircuito, espera_exponencial


def _eventos(app) -> list[EventoSaida]:
    with app.state.sessoes() as sessao:
        return list(sessao.query(EventoSaida).order_by(EventoSaida.id))


def _vencer_esperas(app) -> None:
    with app.state.sessoes() as sessao:
        sessao.query(EventoSaida).update({EventoSaida.proxima_tentativa_em: datetime(2000, 1, 1, tzinfo=UTC)})
        sessao.commit()


def test_cadastro_e_edicao_sao_publicados_no_servico_de_vendas(client, cadastrar, entregador, vendas):
    veiculo = cadastrar(preco="99000")
    client.patch(f"/api/v1/veiculos/{veiculo['id']}", json={"preco": "95000"})

    assert entregador.entregar_pendentes() == 2

    assert [r.url.path for r in vendas.recebidas] == [f"/internal/veiculos/{veiculo['id']}"] * 2
    corpos = [json.loads(r.content) for r in vendas.recebidas]
    assert [(c["preco"], c["versao"]) for c in corpos] == [("99000.00", 1), ("95000.00", 2)]
    assert entregador.pendentes() == 0


def test_vendas_fora_do_ar_nao_perde_o_cadastro(app, cadastrar, entregador, vendas):
    cadastrar()
    vendas.respostas = [httpx.ConnectTimeout("sem resposta")]

    assert entregador.entregar_pendentes() == 0
    evento = _eventos(app)[0]
    assert evento.tentativas == 1
    assert "ConnectTimeout" in evento.ultimo_erro

    assert entregador.entregar_pendentes() == 0  # ainda dentro da espera
    _vencer_esperas(app)
    assert entregador.entregar_pendentes() == 1
    assert _eventos(app)[0].entregue_em is not None


def test_erro_5xx_e_repetido_e_mantem_a_ordem(app, client, cadastrar, entregador, vendas):
    veiculo = cadastrar()
    client.patch(f"/api/v1/veiculos/{veiculo['id']}", json={"cor": "Azul"})
    vendas.respostas = [500]

    assert entregador.entregar_pendentes() == 0
    assert len(vendas.recebidas) == 1

    _vencer_esperas(app)
    assert entregador.entregar_pendentes() == 2
    assert [json.loads(r.content)["versao"] for r in vendas.recebidas[1:]] == [1, 2]


def test_erro_4xx_descarta_o_evento_e_segue(app, cadastrar, entregador, vendas):
    cadastrar()
    cadastrar()
    vendas.respostas = [422]

    assert entregador.entregar_pendentes() == 2

    eventos = _eventos(app)
    assert eventos[0].descartado_em is not None
    assert eventos[1].entregue_em is not None


def test_circuito_abre_depois_de_falhas_seguidas(app, cadastrar, entregador, vendas):
    cadastrar()
    vendas.respostas = [503, 503, 503]
    for _ in range(3):
        _vencer_esperas(app)
        entregador.entregar_pendentes()

    assert entregador.circuito.estado == EstadoCircuito.ABERTO
    _vencer_esperas(app)
    assert entregador.entregar_pendentes() == 0
    assert len(vendas.recebidas) == 3


def test_health_mostra_pendencias_e_circuito(client, cadastrar):
    cadastrar()

    assert client.get("/health").json() == {"status": "ok", "eventos_pendentes": 1, "circuito_vendas": "FECHADO"}
    assert client.get("/health/live").json() == {"status": "ok"}


def test_chamada_envia_token_e_tem_timeout(config, cadastrar, entregador, vendas):
    cadastrar()

    entregador.entregar_pendentes()

    assert vendas.recebidas[0].headers["X-Token-Servico"] == config.token_servico
    assert entregador.cliente.timeout.read == config.timeout_segundos


class _Relogio:
    def __init__(self) -> None:
        self.agora = 0.0

    def __call__(self) -> float:
        return self.agora


def test_circuit_breaker_ciclo_completo():
    relogio = _Relogio()
    circuito = CircuitBreaker(limite_falhas=2, tempo_aberto=10, relogio=relogio)

    circuito.registrar_falha()
    assert circuito.estado == EstadoCircuito.FECHADO
    circuito.registrar_falha()
    assert circuito.estado == EstadoCircuito.ABERTO
    assert not circuito.permite_chamada()

    relogio.agora = 10
    assert circuito.estado == EstadoCircuito.MEIO_ABERTO
    circuito.registrar_falha()
    assert circuito.estado == EstadoCircuito.ABERTO

    relogio.agora = 25
    circuito.registrar_sucesso()
    assert circuito.estado == EstadoCircuito.FECHADO


def test_espera_exponencial_tem_limite():
    assert [espera_exponencial(t) for t in (1, 2, 3, 4)] == [1, 2, 4, 8]
    assert espera_exponencial(20) == 60


def test_criar_tabelas_espera_o_banco_ficar_pronto(monkeypatch):
    chamadas = []

    def create_all(_engine):
        chamadas.append(1)
        if len(chamadas) < 3:
            raise OperationalError("select 1", {}, Exception("banco subindo"))

    monkeypatch.setattr(db.Base.metadata, "create_all", create_all)

    db.criar_tabelas(object(), espera=0)

    assert len(chamadas) == 3


def test_criar_tabelas_desiste_depois_da_ultima_tentativa(monkeypatch):
    def create_all(_engine):
        raise OperationalError("select 1", {}, Exception("banco fora"))

    monkeypatch.setattr(db.Base.metadata, "create_all", create_all)

    with pytest.raises(OperationalError):
        db.criar_tabelas(object(), tentativas=2, espera=0)
