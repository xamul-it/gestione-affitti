def get_routers():
    from .voci import router as voci_router
    return [voci_router]
