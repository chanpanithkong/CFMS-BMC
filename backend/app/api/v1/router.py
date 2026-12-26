from fastapi import APIRouter

from app.api.v1 import (
    auth,
    auth_pin,
    auth_quick,
    billing_pay_fin,
    catalog,
    crm_delivery_rpt,
    customer_screen,
    front_office,
    iam_settings,
    service_ops,
    supply_chain,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(auth_pin.router)
api_router.include_router(auth_quick.router)
api_router.include_router(iam_settings.router)
api_router.include_router(catalog.router)
api_router.include_router(service_ops.router)
api_router.include_router(billing_pay_fin.router)
api_router.include_router(supply_chain.router)
api_router.include_router(crm_delivery_rpt.router)
api_router.include_router(front_office.router)
api_router.include_router(customer_screen.router)
