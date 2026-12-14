"""Which module records the payments of the economic obligations in the tenant (contract §1)."""
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth.dependencies import get_current_active_user
from app.core.database import get_db, get_tenant_schema
from app.core.platform_services import obbligazioni

router = APIRouter(prefix="/obbligazioni", tags=["Obbligazioni"])


@router.get("/gestore")
def leggi_gestore(db: Session = Depends(get_db), tenant_schema: Optional[str] = Depends(get_tenant_schema),
                  current_user=Depends(get_current_active_user)):
    return {"gestore": obbligazioni.gestore(db, tenant_schema)}
