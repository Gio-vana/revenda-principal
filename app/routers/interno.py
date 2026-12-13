import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import services
from app.db import obter_sessao
from app.models import Veiculo
from app.schemas import StatusInformado, VeiculoSaida

SessaoDep = Annotated[Session, Depends(obter_sessao)]


def validar_token_servico(request: Request, x_token_servico: Annotated[str | None, Header()] = None) -> None:
    esperado = request.app.state.config.token_servico
    if not esperado:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Comunicação entre serviços não configurada")
    if not x_token_servico or not hmac.compare_digest(x_token_servico, esperado):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de serviço inválido")


router = APIRouter(
    prefix="/internal", tags=["Interno (serviço a serviço)"], dependencies=[Depends(validar_token_servico)]
)


@router.put(
    "/veiculos/{veiculo_id}/status",
    response_model=VeiculoSaida,
    summary="Recebe do serviço de vendas o novo status do veículo",
)
def atualizar_status(veiculo_id: str, dados: StatusInformado, sessao: SessaoDep) -> Veiculo:
    return services.atualizar_status(sessao, veiculo_id, dados)
