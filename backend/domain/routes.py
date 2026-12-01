from fastapi import APIRouter

from domain import fit_routes, inventory_routes, regime_routes

router = APIRouter()
router.include_router(inventory_routes.router)
router.include_router(fit_routes.router)
router.include_router(regime_routes.router)
