def get_routers():
    from .conti import router as conti_router
    from .voci import router as voci_router
    return [voci_router, conti_router]
