from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import outbox
from app.models import StatusVeiculo, Veiculo
from app.schemas import StatusInformado, VeiculoEdicao, VeiculoEntrada


class ErroNegocio(Exception):
    def __init__(self, mensagem: str, status_http: int) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


class NaoEncontrado(ErroNegocio):
    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, 404)


class Conflito(ErroNegocio):
    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, 409)


def _utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def _publicar(sessao: Session, veiculo: Veiculo) -> None:
    """Agenda o aviso ao serviço de vendas, na mesma transação do cadastro ou da edição."""
    outbox.registrar(
        sessao,
        tipo="veiculo.publicado",
        caminho=f"/internal/veiculos/{veiculo.id}",
        payload={
            "marca": veiculo.marca,
            "modelo": veiculo.modelo,
            "ano": veiculo.ano,
            "cor": veiculo.cor,
            "preco": str(veiculo.preco),
            "versao": veiculo.versao,
        },
    )


def cadastrar_veiculo(sessao: Session, dados: VeiculoEntrada) -> Veiculo:
    veiculo = Veiculo(**dados.model_dump(), versao=1)
    sessao.add(veiculo)
    sessao.flush()
    _publicar(sessao, veiculo)
    sessao.commit()
    return veiculo


def obter_veiculo(sessao: Session, veiculo_id: str) -> Veiculo:
    veiculo = sessao.get(Veiculo, veiculo_id)
    if not veiculo:
        raise NaoEncontrado("Veículo não encontrado")
    return veiculo


def editar_veiculo(sessao: Session, veiculo_id: str, dados: VeiculoEdicao) -> Veiculo:
    veiculo = obter_veiculo(sessao, veiculo_id)
    if veiculo.status != StatusVeiculo.A_VENDA:
        raise Conflito("Só é possível editar veículos que estão à venda")
    for campo, valor in dados.model_dump(exclude_unset=True).items():
        setattr(veiculo, campo, valor)
    veiculo.versao += 1
    _publicar(sessao, veiculo)
    sessao.commit()
    return veiculo


def listar_veiculos(sessao: Session, status: StatusVeiculo | None = None) -> list[Veiculo]:
    consulta = select(Veiculo).order_by(Veiculo.criado_em.desc())
    if status:
        consulta = consulta.where(Veiculo.status == status)
    return list(sessao.scalars(consulta))


def atualizar_status(sessao: Session, veiculo_id: str, informado: StatusInformado) -> Veiculo:
    """Recebe do serviço de vendas o andamento da venda. Avisos antigos ou repetidos não mudam nada."""
    veiculo = obter_veiculo(sessao, veiculo_id)
    if veiculo.status_atualizado_em and _utc(informado.ocorrido_em) <= _utc(veiculo.status_atualizado_em):
        return veiculo
    veiculo.status = informado.status
    veiculo.venda_id = informado.venda_id
    veiculo.status_atualizado_em = informado.ocorrido_em
    sessao.commit()
    return veiculo
