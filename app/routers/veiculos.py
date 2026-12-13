from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app import services
from app.db import obter_sessao
from app.models import StatusVeiculo, Veiculo
from app.schemas import VeiculoEdicao, VeiculoEntrada, VeiculoSaida

router = APIRouter(prefix="/api/v1/veiculos", tags=["Veículos"])
SessaoDep = Annotated[Session, Depends(obter_sessao)]


@router.post(
    "",
    response_model=VeiculoSaida,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar veículo para venda",
    description="Cadastra o veículo e o publica no serviço de vendas, que passa a listá-lo como à venda.",
)
def cadastrar(dados: VeiculoEntrada, sessao: SessaoDep) -> Veiculo:
    return services.cadastrar_veiculo(sessao, dados)


@router.get("", response_model=list[VeiculoSaida], summary="Listar veículos cadastrados")
def listar(sessao: SessaoDep, status: StatusVeiculo | None = None) -> list[Veiculo]:
    return services.listar_veiculos(sessao, status)


@router.get("/{veiculo_id}", response_model=VeiculoSaida, summary="Consultar veículo")
def consultar(veiculo_id: str, sessao: SessaoDep) -> Veiculo:
    return services.obter_veiculo(sessao, veiculo_id)


@router.patch(
    "/{veiculo_id}",
    response_model=VeiculoSaida,
    summary="Editar dados do veículo",
    description="Edição parcial. Só é permitida enquanto o veículo está à venda; a alteração é enviada ao "
    "serviço de vendas.",
)
def editar(veiculo_id: str, dados: VeiculoEdicao, sessao: SessaoDep) -> Veiculo:
    return services.editar_veiculo(sessao, veiculo_id, dados)
