from typing import Annotated
from fastapi import APIRouter, Query, status
from src.shiprocket_app.shiprocket_returns_app.controller import shiprocket_returns_controller
from src.shiprocket_app.shiprocket_returns_app.schemas import (
    CreateReturnRequest,
    CreateReturnResponse,
    ReturnListQuery,
    ReturnListResponse,
)

router = APIRouter(
    prefix="/returns",
    tags=["Shiprocket Returns"],
)


@router.get("", response_model=ReturnListResponse, summary="List return orders")
async def list_returns(query: Annotated[ReturnListQuery, Query()]):
    return await shiprocket_returns_controller.list_returns(query)


@router.post(
    "",
    response_model=CreateReturnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a return order",
    description="Creates a return (status RETURN PENDING): `customer` is where the parcel is picked up, `return_to` is the boutique. No courier is booked and nothing is charged.",
)
async def create_return(request: CreateReturnRequest):
    return await shiprocket_returns_controller.create_return(request)
